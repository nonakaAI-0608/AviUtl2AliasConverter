# -*- coding: utf-8 -*-
"""AviUtl(初代) の .exa / .exo を AviUtl2 の .effect / .object に変換するコア処理。

変換の考え方
  * .exa でフィルタだけのもの（[vo] ヘッダが無い）は .effect にする
  * .exa でオブジェクト（[vo]/[ao] ヘッダ付き）や .exo は .object にする
  * 中間点（chain=1 で繋がった区間）は 1 つのオブジェクトにまとめる
  * スクリプト（アニメーション効果など）は初代の .anm と AviUtl2 の .anm2 の
    ヘッダを読み比べ、項目名（ラベル）や変数名で値を対応付ける
"""
import os
import re
import glob
import unicodedata

DEFAULT_AVIUTL1_DIR = r"C:\aviutl"
DEFAULT_AVIUTL2_DATA = r"C:\ProgramData\aviutl2"
DEFAULT_AVIUTL2_PROG = r"C:\Program Files\AviUtl2"

# ---------------------------------------------------------------------------
# 読み書き
# ---------------------------------------------------------------------------


def read_text(path):
    data = open(path, "rb").read()
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", "replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp932", "replace")


def parse_ini(text):
    """[(section, [(key, value), ...]), ...] を返す（順序を保持）。"""
    sections = []
    cur = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith("[") and line.rstrip().endswith("]"):
            cur = (line.strip()[1:-1], [])
            sections.append(cur)
        elif "=" in line and cur is not None:
            k, v = line.split("=", 1)
            cur[1].append((k, v))
    return sections


# ---------------------------------------------------------------------------
# 値の変換ユーティリティ
# ---------------------------------------------------------------------------

BLEND_MODES = ["通常", "加算", "減算", "乗算", "スクリーン", "オーバーレイ",
               "比較(明)", "比較(暗)", "輝度", "色差", "陰影", "明暗", "差分"]
TEXT_DECO = ["標準文字", "影付き文字", "影付き文字(薄)", "縁取り文字", "縁取り文字(細)"]
TEXT_ALIGN = ["左寄せ[上]", "中央揃え[上]", "右寄せ[上]",
              "左寄せ[中]", "中央揃え[中]", "右寄せ[中]",
              "左寄せ[下]", "中央揃え[下]", "右寄せ[下]",
              "縦書 上寄[右]", "縦書 中央[右]", "縦書 下寄[右]",
              "縦書 上寄[中]", "縦書 中央[中]", "縦書 下寄[中]",
              "縦書 上寄[左]", "縦書 中央[左]", "縦書 下寄[左]"]
FIGURES = ["背景", "円", "四角形", "三角形", "五角形", "六角形", "星型"]
GRAD_SHAPES = ["線形", "円形", "四角形", "凸形"]
DISP_TYPES = ["移動変形", "拡大変形", "回転変形"]

# 初代の移動方法番号（effect.conf の [OldScript.trackmode] と同じ）
TRACK_MODES = {1: "直線移動", 2: "補間移動", 3: "瞬間移動", 4: "直線移動",
               5: "移動量指定", 6: "ランダム移動", 7: "補間移動", 8: "反復移動"}

# 初代 アニメーション効果 / カスタムオブジェクト / カメラ効果 の組み込み番号
OLD_BUILTIN = {
    "アニメーション効果": ["震える", "振り子", "弾む", "座標の拡大縮小(個別オブジェクト)", "画面外から登場",
                    "ランダム方向から登場", "拡大縮小して登場", "ランダム間隔で落ちながら登場", "弾んで登場",
                    "広がって登場", "起き上がって登場", "何処からともなく登場", "反復移動",
                    "座標の回転(個別オブジェクト)", "立方体(カメラ制御)", "球体(カメラ制御)", "砕け散る",
                    "点滅", "点滅して登場", "簡易変形", "簡易変形(カメラ制御)", "リール回転", "万華鏡",
                    "円形配置", "ランダム配置"],
    "カスタムオブジェクト": ["集中線", "走査線", "カウンター", "レンズフレア", "雲", "星", "雪", "雨",
                    "ランダム小物配置(カメラ制御)", "ライン(移動軌跡)", "扇型", "多角形", "周辺ボケ光量",
                    "フレア", "水面"],
    "カメラ効果": ["手ぶれ", "目標中心回転", "目標サイズ固定視野角"],
}
SCRIPT_EFFECTS = {"アニメーション効果": ("anm", "anm2"), "カスタムオブジェクト": ("obj", "obj2"),
                  "カメラ効果": ("cam", "cam2"), "シーンチェンジ": ("scn", "scn2")}

MEDIA_VIDEO = {"テキスト", "図形", "動画ファイル", "画像ファイル", "フレームバッファ", "シーン",
               "カスタムオブジェクト", "音声波形表示", "直前オブジェクト", "パーティクル出力"}
MEDIA_AUDIO = {"音声ファイル", "シーン(音声)"}
CONTROL_OBJ = {"カメラ制御", "グループ制御", "時間制御", "グループ制御(音声)", "部分フィルタ",
               "時間制御(オブジェクト)"}
# 項目名の対応を確認済みの標準エフェクト
KNOWN_BUILTINS = {
    "標準描画", "拡張描画", "標準再生", "テキスト", "図形", "動画ファイル", "画像ファイル", "音声ファイル",
    "フレームバッファ", "座標", "拡大率", "透明度", "回転", "色調補正", "ぼかし", "境界ぼかし", "発光",
    "グロー", "閃光", "拡散光", "縁取り", "シャドー", "振動", "方向ブラー", "放射ブラー", "モザイク",
    "単色化", "ミラー", "反転", "クリッピング", "斜めクリッピング", "領域拡張", "リサイズ", "凸エッジ",
    "エッジ抽出", "シャープ", "グラデーション", "ディスプレイスメントマップ", "ノイズ", "マスク", "色ずれ",
    "ラスター", "波紋", "ルミナンスキー", "カラーキー", "クロマキー", "特定色域変換", "スクリプト制御",
    "拡張色調補正", "フェード", "ワイプ", "画像ループ", "極座標変換", "シーン", "直前オブジェクト",
    "部分フィルタ", "時間制御", "グループ制御", "カメラ制御", "インターレース解除", "オブジェクト分割",
}
DRAW_EFFECTS = {"標準描画", "拡張描画", "基本出力", "標準再生", "音声再生", "パーティクル出力"}


def num_decimals(s):
    s = s.strip()
    return len(s.split(".", 1)[1]) if "." in s else 0


def fmt_num(v, dec):
    try:
        f = float(v)
    except ValueError:
        return v
    if dec <= 0:
        return str(int(round(f)))
    return "%.*f" % (dec, f)


def step_decimals(step):
    if step is None:
        return None
    try:
        st = float(step)
    except ValueError:
        return None
    for d, v in ((0, 1.0), (1, 0.1), (2, 0.01), (3, 0.001)):
        if st >= v - 1e-9:
            return d
    return 3


def to_hex_color(v):
    """'0xff00aa' / 'ff00aa' / 16711935 / nil を AviUtl2 の 'ff00aa' / '' にする。"""
    v = v.strip().strip('"')
    if v in ("", "nil", "-1"):
        return ""
    if v.lower().startswith("0x"):
        try:
            return "%06x" % (int(v, 16) & 0xFFFFFF)
        except ValueError:
            return None
    if re.fullmatch(r"[0-9a-fA-F]{6}", v):
        return v.lower()
    try:
        return "%06x" % (int(float(v)) & 0xFFFFFF)
    except ValueError:
        return None


def decode_exo_text(hexstr):
    """初代 exo の text=（UTF-16LE の16進）を文字列にする。"""
    try:
        raw = bytes.fromhex(hexstr.strip())
    except ValueError:
        return hexstr
    s = raw.decode("utf-16le", "replace")
    s = s.split("\x00", 1)[0]
    return s.replace("\r\n", "\n")


def escape_aup2_text(s):
    return s.replace("\\", "\\\\").replace("\r\n", "\n").replace("\n", "\\n")


# ---------------------------------------------------------------------------
# トラックバー（移動方法）
# ---------------------------------------------------------------------------


class Converter:
    def __init__(self, aviutl1_dir=DEFAULT_AVIUTL1_DIR, aviutl2_data=DEFAULT_AVIUTL2_DATA,
                 aviutl2_prog=DEFAULT_AVIUTL2_PROG):
        self.aviutl1_dir = aviutl1_dir
        self.aviutl2_data = aviutl2_data
        self.aviutl2_prog = aviutl2_prog
        self.old_scripts = {}   # (ext, name) -> ScriptDef
        self.new_scripts = {}   # (ext, name) -> ScriptDef
        self.new_effect_names = set()
        self.old_script_keys = {}  # OldScript.<effect> の読み替え
        self.old_effect_rename = {"拡張描画": "標準描画", "標準再生": "音声再生"}
        self._indexed = False

    # ---- スクリプトの索引 -------------------------------------------------
    def index(self):
        if self._indexed:
            return
        self._indexed = True
        # 初代
        if os.path.isdir(self.aviutl1_dir):
            for ext in ("anm", "obj", "cam", "scn", "tra"):
                for p in glob.glob(os.path.join(self.aviutl1_dir, "**", "*." + ext), recursive=True):
                    special = os.path.dirname(p).lower() == self.aviutl1_dir.lower() and \
                        os.path.basename(p).lower().startswith("exedit.")
                    for sd in parse_script_file(p, ext, special):
                        self.old_scripts.setdefault((ext, sd.name), sd)
        # AviUtl2（本体同梱 → ProgramData の順）
        for ext in ("anm2", "obj2", "cam2", "scn2", "tra2"):
            p = os.path.join(self.aviutl2_prog, "script." + ext)
            if os.path.isfile(p):
                for sd in parse_script_file(p, ext, True):
                    self.new_scripts.setdefault((ext, sd.name), sd)
            sdir = os.path.join(self.aviutl2_data, "Script")
            for p in glob.glob(os.path.join(sdir, "**", "*." + ext), recursive=True):
                for sd in parse_script_file(p, ext, False):
                    self.new_scripts.setdefault((ext, sd.name), sd)
        # AviUtl2 の利用可能エフェクト名
        ini = os.path.join(self.aviutl2_data, "aviutl2.ini")
        if os.path.isfile(ini):
            for m in re.finditer(r"^\[Effect\.(.+)\]\s*$", read_text(ini), re.M):
                self.new_effect_names.add(m.group(1))
        # effect.conf の読み替え表
        for conf in (os.path.join(self.aviutl2_prog, "effect.conf"),
                     os.path.join(self.aviutl2_data, "effect.conf")):
            if not os.path.isfile(conf):
                continue
            for sec, items in parse_ini(read_text(conf)):
                if sec == "OldScript":
                    for k, v in items:
                        self.old_effect_rename[k] = v
                elif sec.startswith("OldScript.") and sec not in (
                        "OldScript.trackmode", "OldScript.アニメーション効果",
                        "OldScript.カスタムオブジェクト", "OldScript.カメラ効果"):
                    d = self.old_script_keys.setdefault(sec[len("OldScript."):], {})
                    for k, v in items:
                        d.setdefault(k, v)

    def find_new_script(self, ext2, old_name):
        if (ext2, old_name) in self.new_scripts:
            return self.new_scripts[(ext2, old_name)]
        cands = [sd for (e, n), sd in self.new_scripts.items()
                 if e == ext2 and sd.section == old_name]
        if not cands and "@" in old_name:
            sec = old_name.split("@", 1)[0]
            cands = [sd for (e, n), sd in self.new_scripts.items()
                     if e == ext2 and sd.section == sec]
        return cands[0] if cands else None

    def movement_exists(self, name):
        if name in TRACK_MODES.values() or name in ("移動無し",):
            return True
        return ("tra2", name) in self.new_scripts or self.find_new_script("tra2", name) is not None

    # ---- トラック値 --------------------------------------------------------
    def conv_track(self, raw, dec=None, log=None):
        """初代のトラック値 'a,b,mode[,param]' を AviUtl2 形式にする。
        戻り値: (値リスト, 移動方法文字列 or None)"""
        parts = raw.split(",")
        if len(parts) == 1:
            d = dec if dec is not None else num_decimals(parts[0])
            return [fmt_num(parts[0], d)], None
        a, b = parts[0], parts[1]
        mode = parts[2] if len(parts) > 2 else "1"
        param = parts[3] if len(parts) > 3 else None
        d = dec if dec is not None else max(num_decimals(a), num_decimals(b))
        vals = [fmt_num(a, d), fmt_num(b, d)]
        script = None
        if "@" in mode:
            num, script = mode.split("@", 1)
        else:
            num = mode
        try:
            n = int(num)
        except ValueError:
            n = 1
        flags = 0
        if n & 64:
            flags |= 1  # 加速
        if n & 32:
            flags |= 2  # 減速
        base = n & 31
        if script:
            name = script
            if not self.movement_exists(name) and log is not None:
                log.append("移動方法スクリプト「%s」が AviUtl2 側に見つかりません（同名の .tra2 が必要）" % name)
        else:
            name = TRACK_MODES.get(base, "直線移動")
            if base == 4:
                flags |= 4  # 中間点無視
            if base == 7 and not (flags & 3):
                flags |= 3  # 加減速移動
            if base not in TRACK_MODES and log is not None:
                log.append("不明な移動方法番号 %s を直線移動にしました" % num)
        mv = "%s,%d" % (name, flags)
        if param is not None and param != "":
            try:
                pf = float(param)
                param = str(int(pf)) if pf == int(pf) else repr(pf)
            except ValueError:
                pass
            mv += "|" + param
        return vals, mv

    # ---- エフェクト変換 ------------------------------------------------------
    def convert_effect(self, items, log):
        """初代のエフェクト1つ（[(key,value)]）を AviUtl2 の [(key,value)] にする。"""
        d = dict(items)
        name = d.get("_name", "")
        out = []
        if d.get("_disable") == "1":
            disable = True
        else:
            disable = False
        if name in SCRIPT_EFFECTS:
            eff_name, kv = self.convert_script_effect(name, d, log)
        else:
            eff_name, kv = self.convert_builtin(name, items, log)
        out.append(("effect.name", eff_name))
        if disable:
            out.append(("effect.disable", "1"))
        out.extend(kv)
        return out

    def convert_builtin(self, name, items, log):
        new_name = self.old_effect_rename.get(name, name)
        renames = dict(self.old_script_keys.get(name, {}))
        renames.update(self.old_script_keys.get(new_name, {}) if new_name != name else {})
        d = dict(items)
        drop = {"_name", "_disable", "_fold_gui", "_group"}
        if new_name == "テキスト":
            drop |= {"soft", "monospace", "precision"}
            renames["移動座標上に表示する"] = "移動座標上に表示"
        if name == "ミラー":  # AviUtl2 ではスクリプト（script.anm2）
            renames.update({"境界": "境目調整", "type": "ミラーの方向"})
        if name == "リサイズ":
            renames.setdefault("ドット数でサイズ指定", "ピクセル数でサイズ指定")
        if name == "シャドー":
            new_name = "ドロップシャドウ"
            renames.update({"color": "影色", "file": "パターン画像"})
        if name in ("カメラ制御", "グループ制御"):
            renames.update({"目標ﾚｲﾔ": "目標レイヤー", "range": "対象レイヤー数"})
            if d.get("Zバッファ/シャドウマップを有効にする") == "1":
                log.append("カメラ制御の「Zバッファ/シャドウマップを有効にする」は AviUtl2 に無いため除外しました")
            drop |= {"Zバッファ/シャドウマップを有効にする"}
        if name == "ディスプレイスメントマップ":
            log.append("ディスプレイスメントマップの「マップの種類」は手動で確認してください")
        if name == "拡張色調補正":
            log.append("拡張色調補正は AviUtl2 で項目が変わったため値は引き継げません（手動で再設定してください）")
            return new_name, []
        if new_name not in self.new_effect_names and self.new_effect_names:
            log.append("エフェクト「%s」は AviUtl2 の一覧に見つかりません" % new_name)
        elif name not in KNOWN_BUILTINS:
            log.append("「%s」は変換表が無いため、項目名をそのまま書き出しました（要確認）" % name)
        out = []
        seen = set()
        for k, v in items:
            if k in drop:
                continue
            nk = renames.get(k, k)
            # 色の no_color 指定
            if k in ("no_color", "no_color2"):
                if v == "1":
                    target = renames.get("color" if k == "no_color" else "color2")
                    if target:
                        out = [(a, b) for a, b in out if a != target]
                        out.append((target, ""))
                        seen.add(target)
                continue
            if nk in seen:
                continue
            nv = v
            if (k == "blend" or nk == "合成モード") and re.fullmatch(r"\d+", v):
                i = int(v)
                nv = BLEND_MODES[i] if i < len(BLEND_MODES) else "通常"
                if nv == "陰影":
                    log.append("合成モード「陰影」は AviUtl2 に無い可能性があります")
            elif new_name == "テキスト" and k == "type":
                nv = TEXT_DECO[int(v)] if v.isdigit() and int(v) < len(TEXT_DECO) else v
            elif new_name == "テキスト" and k == "align":
                nv = TEXT_ALIGN[int(v)] if v.isdigit() and int(v) < len(TEXT_ALIGN) else v
            elif k == "text" and name in ("テキスト", "スクリプト制御"):
                nk = "テキスト" if name == "テキスト" else "スクリプト"
                nv = escape_aup2_text(decode_exo_text(v))
            elif new_name == "図形" and k == "type":
                nv = FIGURES[int(v)] if v.isdigit() and int(v) < len(FIGURES) else v
            elif new_name == "図形" and k == "name":
                if v:
                    nk, nv = "図形の種類", v
                    log.append("図形のカスタム画像「%s」はそのまま書き出しました（要確認）" % v)
                else:
                    continue
            elif new_name in ("グラデーション", "グロー") and k == "type":
                nv = GRAD_SHAPES[int(v)] if v.isdigit() and int(v) < len(GRAD_SHAPES) else v
            elif new_name == "ディスプレイスメントマップ" and k == "type":
                nv = DISP_TYPES[int(v)] if v.isdigit() and int(v) < len(DISP_TYPES) else v
            elif name == "ミラー" and k == "type":
                nv = {"0": "下側", "1": "上側", "2": "右側", "3": "左側"}.get(v, v)
                log.append("ミラーの方向は初代とAviUtl2で番号の並びが違う可能性があります（要確認）")
            elif k in ("color", "color2", "color_yc", "color_yc2") or nk.endswith("色"):
                c = to_hex_color(v)
                if c is not None:
                    nv = c
            elif k == "file" or nk in ("ファイル", "パターン画像"):
                nv = v
            elif k in ("type", "mode", "name", "calc") and re.fullmatch(r"-?\d+|:\d+", v):
                log.append("%s の「%s」(%s=%s) は数値のまま書き出しました（要確認）" % (new_name, nk, k, v))
            elif "," in v and re.fullmatch(r"-?[\d.]+,-?[\d.]+(,.*)?", v):
                vals, mv = self.conv_track(v, None, log)
                nv = ",".join(vals + ([mv] if mv else []))
            if k == "回転" and new_name == "標準描画":
                nk = "Z軸回転"
            out.append((nk, nv))
            seen.add(nk)
        return new_name, out

    def convert_script_effect(self, kind, d, log):
        ext1, ext2 = SCRIPT_EFFECTS[kind]
        old_name = d.get("name", "")
        if not old_name:
            try:
                old_name = OLD_BUILTIN.get(kind, [])[int(d.get("type", "0"))]
            except (ValueError, IndexError):
                log.append("%s の組み込み番号 %s が不明です" % (kind, d.get("type")))
                return kind, []
        old_sd = self.old_scripts.get((ext1, old_name))
        new_sd = self.find_new_script(ext2, old_name)
        eff_name = new_sd.name if new_sd else old_name
        if not new_sd:
            log.append("スクリプト「%s」の AviUtl2 版（.%s）が見つかりません。名前だけそのまま書き出しました" % (old_name, ext2))
        if not old_sd:
            log.append("初代のスクリプト「%s」（.%s）が見つからないため、項目名を推測で対応付けます" % (old_name, ext1))

        # 初代側の値を集める：(種類, 変数, ラベル, 値)
        olds = []
        for i in range(4):
            key = "track%d" % i
            if key in d:
                label = old_sd.label_of("track%d" % i) if old_sd else None
                olds.append(("track", key, label, d[key]))
        if "check0" in d:
            label = old_sd.label_of("check0") if old_sd else None
            olds.append(("check", "check0", label, d["check0"]))
        if "color" in d:
            olds.append(("color", "color", old_sd.label_of("color") if old_sd else None, d["color"]))
        if "file" in d:
            olds.append(("file", "file", old_sd.label_of("file") if old_sd else None, d["file"]))
        for var, val in parse_lua_assigns(d.get("param", "")):
            olds.append(("dialog", var, old_sd.label_of(var) if old_sd else None, val))

        out = []
        if not new_sd:
            # 対応表が無い：初代のラベル（分かれば）か変数名で書き出す
            seen = set()
            for typ, var, label, val in olds:
                if old_sd and label is None and typ in ("track", "check"):
                    continue  # 初代でも使われていない項目
                k = label or var
                if k in seen:
                    k = var
                if k in seen:
                    continue
                seen.add(k)
                out.append((k, val))
            return eff_name, out

        used = set()
        for typ, var, label, val in olds:
            item = new_sd.find(var, label, used)
            if item is None:
                # 初代でスクリプト固有の意味を持つ項目は警告
                if typ == "track" and old_sd and old_sd.label_of(var) is None:
                    continue  # 初代でも未使用のトラック
                if typ == "check" and old_sd and old_sd.label_of("check0") is None:
                    continue
                log.append("「%s」の項目「%s」(%s=%s) は AviUtl2 版に対応する項目がありません" % (
                    eff_name, label or var, var, val))
                continue
            used.add(item.key)
            kv = self.value_for_item(item, typ, val, log)
            if kv is not None:
                out.append((item.label, kv))
        out = apply_quirks(old_name, d, out, log)
        return eff_name, out

    def value_for_item(self, item, typ, val, log):
        t = item.type
        val = val.strip()
        if t == "track":
            dec = step_decimals(item.step)
            if dec is None:
                dec = 0
            vals, mv = self.conv_track(val, dec, log)
            return ",".join(vals + ([mv] if mv else []))
        if t in ("check", "checksection"):
            v = val.split(",")[0]
            on = v not in ("0", "false", "nil", "", "0.0", "0.00")
            s = "1" if on else "0"
            return s + "|0" if t == "checksection" else s
        if t == "color":
            c = to_hex_color(val)
            if c is None:
                log.append("色「%s」の値 %s を変換できませんでした（初期値のままにします）" % (item.label, val))
                return None
            return c
        if t == "select":
            v = val.split(",")[0]
            for lab, num in item.options:
                if num == v:
                    return lab
            return v
        if t in ("file", "font", "text", "figure"):
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
            return escape_aup2_text(val.replace("\\\\", "\\"))
        return val  # value 等は Lua の式のまま

    # ---- ファイル単位の変換 --------------------------------------------------
    def convert_file(self, path, force_effect=False):
        """戻り値: (拡張子 'effect' or 'object', 出力テキスト, ログ一覧)"""
        self.index()
        log = []
        secs = parse_ini(read_text(path))
        ext = os.path.splitext(path)[1].lower()
        if ext == ".exo" or any(s == "exedit" for s, _ in secs):
            return self._convert_exo(secs, log, force_effect)
        return self._convert_exa(secs, log, force_effect)

    def _convert_exa(self, secs, log, force_effect):
        header = None
        effects = []
        for s, items in secs:
            if s in ("vo", "ao", "v", "a"):
                header = dict(items)
            elif re.fullmatch(r"(vo|ao|v|a)\.\d+", s):
                effects.append(items)
        if header is None or force_effect:
            return "effect", self._write_effect(effects, log), log
        length = int(header.get("length", "1") or 1)
        obj = {"frames": [0, max(0, length - 1)], "effects": [effects], "layer": 0, "header": header}
        return "object", self._write_objects([obj], log), log

    def _convert_exo(self, secs, log, force_effect):
        objs = {}
        order = []
        for s, items in secs:
            m = re.fullmatch(r"(\d+)(?:\.(\d+))?", s)
            if not m:
                continue
            idx = int(m.group(1))
            if m.group(2) is None:
                objs[idx] = {"header": dict(items), "effects": []}
                order.append(idx)
            elif idx in objs:
                objs[idx]["effects"].append(items)
        # 中間点（chain=1）をまとめる
        merged = []
        for idx in order:
            o = objs[idx]
            h = o["header"]
            st, en = int(h.get("start", "1")), int(h.get("end", "1"))
            layer = int(h.get("layer", "1"))
            if h.get("chain") == "1" and merged and merged[-1]["layer"] == layer:
                prev = merged[-1]
                prev["frames"][-1:] = [st - 1, en - 1]  # 前区間の終端 → 中間点
                prev["effects"].append(o["effects"])
                continue
            merged.append({"header": h, "layer": layer, "frames": [st - 1, en - 1], "effects": [o["effects"]]})
        if not merged:
            log.append("オブジェクトが見つかりませんでした")
            return "object", "", log
        if force_effect:
            log.append("フィルタ部分のみ .effect に変換しました（先頭オブジェクトのみ）")
            return "effect", self._write_effect(merged[0]["effects"][0], log), log
        base_f = min(o["frames"][0] for o in merged)
        base_l = min(o["layer"] for o in merged)
        for o in merged:
            o["frames"] = [f - base_f for f in o["frames"]]
            o["layer"] -= base_l
        return "object", self._write_objects(merged, log), log

    # ---- 書き出し -----------------------------------------------------------
    def _filter_only(self, effects, log):
        res = []
        for items in effects:
            n = dict(items).get("_name", "")
            if n in MEDIA_VIDEO or n in MEDIA_AUDIO or n in DRAW_EFFECTS or n in CONTROL_OBJ:
                log.append("「%s」はフィルタではないため .effect から除外しました" % n)
                continue
            res.append(items)
        return res

    def _write_effect(self, effects, log):
        lines = []
        for i, items in enumerate(self._filter_only(effects, log)):
            lines.append("[Effect.%d]" % i)
            for k, v in self.convert_effect(items, log):
                lines.append("%s=%s" % (k, v))
        return "\n".join(lines) + "\n"

    def _merge_segments(self, seg_effects, log):
        """区間ごとのエフェクト一覧（初代）を、中間点付きの1つの一覧（AviUtl2）にまとめる。"""
        conv = [[self.convert_effect(items, log) for items in seg] for seg in seg_effects]
        if len(conv) == 1:
            return [[(k, v) for k, v in eff] for eff in conv[0]]
        base = conv[0]
        result = []
        for ei, eff in enumerate(base):
            new_eff = []
            for k, v in eff:
                seq = []
                for seg in conv:
                    sd = dict(seg[ei]) if ei < len(seg) else {}
                    seq.append(sd.get(k, v))
                new_eff.append((k, merge_track_values(seq)))
            result.append(new_eff)
        return result

    def _write_objects(self, objs, log):
        single = len(objs) == 1
        lines = []
        for oi, o in enumerate(objs):
            effects = self._merge_segments(o["effects"], log)
            effects = self._arrange(effects, log)
            h = o["header"]
            frames = ",".join(str(f) for f in o["frames"])
            if single:
                lines.append("[Object]")
                lines.append("frame=%s" % frames)
                prefix = "Object"
            else:
                lines.append("[%d]" % oi)
                lines.append("layer=%d" % o["layer"])
                if h.get("group"):
                    lines.append("group=%s" % h["group"])
                lines.append("frame=%s" % frames)
                prefix = str(oi)
            # AviUtl2 で保存した見本で確認済みのキー
            if h.get("camera") == "1":
                lines.append("camera=1")
            if h.get("clipping") == "1":
                lines.append("clipping.upper=1")
            for ei, eff in enumerate(effects):
                lines.append("[%s.%d]" % (prefix, ei))
                for k, v in eff:
                    lines.append("%s=%s" % (k, v))
        return "\n".join(lines) + "\n"

    def _arrange(self, effects, log):
        """AviUtl2 の並び（素材 → 描画 → フィルタ）に並べ替える。"""
        if not effects:
            return effects
        names = [dict(e).get("effect.name") for e in effects]
        first = names[0]
        draw_idx = [i for i, n in enumerate(names) if n in ("標準描画", "基本出力", "音声再生")]
        if draw_idx:
            di = draw_idx[-1]
            draw = effects[di]
            rest = effects[:di] + effects[di + 1:]
            if first == "フレームバッファ" and dict(draw).get("effect.name") == "標準描画":
                keep = ("X", "Y", "拡大率", "透明度", "合成モード")
                draw = [("effect.name", "基本出力")] + [(k, v) for k, v in draw if k in keep]
            return [rest[0], draw] + rest[1:]
        if first in MEDIA_VIDEO or first in MEDIA_AUDIO or first in CONTROL_OBJ:
            return effects
        # フィルタだけのオブジェクト（フィルタオブジェクト）は、AviUtl2 でもフィルタをそのまま並べる
        return effects


def apply_quirks(old_name, d, out, log):
    """スクリプト固有の読み替え（初代と AviUtl2 版で意味が変わったもの）。"""
    if old_name in ("トライトーン@T_Color_Module", "トライトーン"):
        kv = dict(out)
        if d.get("check0", "1") == "0":
            # 初代で「新バージョン」OFF のときは 0/128/255 固定で動いていた
            kv.update({"飽和点1": "0", "中心点": "128", "飽和点2": "255"})
        else:
            a, b = kv.get("飽和点1"), kv.get("飽和点2")
            try:
                if a is not None and b is not None and "," not in a + b and float(a) > float(b):
                    kv["飽和点1"], kv["飽和点2"] = b, a
            except ValueError:
                pass
        out = [(k, kv[k]) for k, _ in out]
    return out


def merge_track_values(seq):
    """区間ごとの値 ['0.00,10.00,直線移動,0', '10.00,20.00,直線移動,0'] を
    中間点付き '0.00,10.00,20.00,直線移動,0' にする。"""
    if all(s == seq[0] for s in seq) and "," not in seq[0]:
        return seq[0]
    pts = []
    mv = None
    for s in seq:
        parts = s.split(",")
        nums = []
        for p in parts:
            if re.fullmatch(r"-?\d+(\.\d+)?", p):
                nums.append(p)
            else:
                break
        if not nums or (len(nums) == 1 and len(parts) > 1):
            # 数値ではない項目（文字列など）は最初の区間の値を使う
            return seq[0]
        if len(nums) == 1:
            a = b = nums[0]
        else:
            a, b = nums[0], nums[-1]
            if mv is None and len(parts) > len(nums):
                mv = ",".join(parts[len(nums):])
        if not pts:
            pts.append(a)
        pts.append(b)
    if mv is None:
        mv = "直線移動,0"
    if len(set(pts)) == 1:
        return pts[0]
    return ",".join(pts) + "," + mv


# ---------------------------------------------------------------------------
# スクリプトのヘッダ解析
# ---------------------------------------------------------------------------


class Item:
    def __init__(self, type_, var, label, default="", step=None, options=None):
        self.type = type_
        self.var = var
        self.label = label
        self.default = default
        self.step = step
        self.options = options or []

    @property
    def key(self):
        return (self.var, self.label)


class ScriptDef:
    def __init__(self, name, section, path):
        self.name = name
        self.section = section
        self.path = path
        self.items = []

    def label_of(self, var):
        for it in self.items:
            if it.var == var:
                return it.label
        return None

    def find(self, var, label, used):
        for it in self.items:
            if it.key in used:
                continue
            if var and it.var == var:
                return it
        if label:
            for norm in (lambda x: x, norm_label, loose_label):
                want = norm(label)
                for it in self.items:
                    if it.key not in used and norm(it.label) == want:
                        return it
        return None


def norm_label(s):
    """全角/半角カナ・英数字の揺れをそろえる（ﾎﾞｶｼ → ボカシ など）。"""
    return unicodedata.normalize("NFKC", s).strip().lower()


def loose_label(s):
    """「速度方向(度)」と「速度方向」のような括弧・記号違いも同じとみなす。"""
    s = norm_label(s)
    s = re.sub(r"\(.*?\)|\[.*?\]", "", s)
    return re.sub(r"[%\s:：]", "", s)


def split_top(s, sep):
    """括弧・引用符の外側だけで分割する。"""
    out, depth, q, cur = [], 0, None, []
    i = 0
    while i < len(s):
        c = s[i]
        if q:
            cur.append(c)
            if c == "\\" and i + 1 < len(s):
                cur.append(s[i + 1])
                i += 1
            elif c == q:
                q = None
        elif c in "\"'":
            q = c
            cur.append(c)
        elif c in "{([":
            depth += 1
            cur.append(c)
        elif c in "})]":
            depth -= 1
            cur.append(c)
        elif c == sep and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur))
    return out


def parse_lua_assigns(s):
    res = []
    for part in split_top(s, ";"):
        part = part.strip()
        if not part:
            continue
        part = re.sub(r"^local\s+", "", part)
        m = re.match(r"([A-Za-z_][\w.]*)\s*=\s*(.*)$", part, re.S)
        if m:
            res.append((m.group(1), m.group(2).strip()))
    return res


HEADER_RE = re.compile(r"^--(track|check|checksection|color|file|font|text|figure|value|select|dialog)(\d*)(?:@([^:]+))?:(.*)$")


def parse_header_line(line, items):
    m = HEADER_RE.match(line.strip())
    if not m:
        return
    kind, num, var, rest = m.groups()
    rest = rest.strip()
    if kind == "dialog":
        for ent in split_top(rest, ";"):
            ent = ent.strip()
            if not ent:
                continue
            mm = re.match(r"(.*?),\s*(?:local\s+)?([A-Za-z_]\w*)\s*=\s*(.*)$", ent, re.S)
            if not mm:
                continue
            lab, v, dv = mm.groups()
            typ = "value"
            if "/" in lab:
                lab, t = lab.rsplit("/", 1)
                typ = {"chk": "check", "col": "color", "fig": "figure", "fil": "file", "font": "font"}.get(t, "value")
            items.append(Item(typ, v, lab, dv))
        return
    fields = split_top(rest, ",")
    if kind == "track":
        v = var or "track%s" % (num or "0")
        label = fields[0]
        step = fields[4] if len(fields) > 4 and fields[4].strip() else None
        items.append(Item("track", v, label, fields[3] if len(fields) > 3 else "", step))
    elif kind in ("check", "checksection"):
        v = var or "check%s" % (num or "0")
        items.append(Item(kind, v, fields[0], fields[1] if len(fields) > 1 else "0"))
    elif kind == "color":
        if var:
            items.append(Item("color", var, fields[0], fields[1] if len(fields) > 1 else ""))
        else:
            items.append(Item("color", "color", "色", fields[0] if fields else ""))
    elif kind == "select":
        head = fields[0]
        label = head.split("=", 1)[0]
        opts = []
        for f in fields[1:]:
            if "=" in f:
                a, b = f.rsplit("=", 1)
                opts.append((a, b.strip()))
        items.append(Item("select", var, label, head.split("=", 1)[1] if "=" in head else "", None, opts))
    elif kind == "file" and not var:
        items.append(Item("file", "file", "ファイル"))
    else:
        items.append(Item(kind, var or kind, fields[0], fields[1] if len(fields) > 1 else ""))


def parse_script_file(path, ext, special):
    try:
        text = read_text(path)
    except OSError:
        return []
    base = os.path.splitext(os.path.basename(path))[0]
    multi = base.startswith("@") or special
    defs = []
    if multi:
        cur = None
        for line in text.splitlines():
            if line.startswith("@") and not line.startswith("@@"):
                sec = line[1:].strip()
                name = sec if special else "%s@%s" % (sec, base[1:])
                cur = ScriptDef(name, sec, path)
                defs.append(cur)
            elif cur is not None and line.startswith("--"):
                parse_header_line(line, cur.items)
    else:
        sd = ScriptDef(base, base, path)
        for line in text.splitlines():
            if line.startswith("--"):
                parse_header_line(line, sd.items)
        defs.append(sd)
    return defs


def output_path(src, kind, out_dir=None):
    base = os.path.splitext(os.path.basename(src))[0]
    d = out_dir or os.path.dirname(src)
    return os.path.join(d, base + "." + kind)


def write_output(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)

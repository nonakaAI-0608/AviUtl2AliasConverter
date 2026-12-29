# -*- coding: utf-8 -*-
"""AviUtl エイリアス変換ツール（.exa/.exo → AviUtl2 の .effect/.object）"""
import os
import sys
import glob
import configparser
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import alias_core as ac  # noqa: E402
import soft_theme  # noqa: E402

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    HAS_DND = True
except ImportError:
    HAS_DND = False

# EXE 版（PyInstaller）では EXE と同じフォルダに設定を置く
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
INI = os.path.join(APP_DIR, "alias_converter.ini")
COLOR_OK, COLOR_WARN, COLOR_ERR = "#4F7A3F", "#B0701C", "#B3362B"
DEFAULT_OUT = os.path.join(ac.DEFAULT_AVIUTL2_DATA, "Alias", "初代から変換")


def collect(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for ext in ("exa", "exo"):
                files += glob.glob(os.path.join(p, "**", "*." + ext), recursive=True)
        elif p.lower().endswith((".exa", ".exo")):
            files.append(p)
    return files


def unique_path(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 2
    while os.path.exists("%s (%d)%s" % (base, i, ext)):
        i += 1
    return "%s (%d)%s" % (base, i, ext)


class App:
    def __init__(self, root):
        self.root = root
        root.title("AviUtl エイリアス変換（exa/exo → effect/object）")
        self.cfg = configparser.ConfigParser()
        self.cfg.read(INI, encoding="utf-8")
        g = lambda k, d: self.cfg.get("settings", k, fallback=d)
        self.v_out_mode = tk.StringVar(value=g("out_mode", "folder"))
        self.v_out_dir = tk.StringVar(value=g("out_dir", DEFAULT_OUT))
        self.v_force_effect = tk.BooleanVar(value=g("force_effect", "0") == "1")
        self.v_overwrite = tk.BooleanVar(value=g("overwrite", "0") == "1")
        self.v_av1 = tk.StringVar(value=g("aviutl1_dir", ac.DEFAULT_AVIUTL1_DIR))
        self.v_av2d = tk.StringVar(value=g("aviutl2_data", ac.DEFAULT_AVIUTL2_DATA))
        self.v_av2p = tk.StringVar(value=g("aviutl2_prog", ac.DEFAULT_AVIUTL2_PROG))
        self.files = []
        self.done = set()  # 変換済み（次の「変換する」では飛ばす）
        self.converter = None
        self.converter_key = None
        self._build()
        # 全部が見える大きさで開き、それより小さくできないようにする
        root.update_idletasks()
        w, h = max(900, root.winfo_reqwidth()), root.winfo_reqheight()
        root.geometry("%dx%d" % (w, h))
        root.minsize(root.winfo_reqwidth(), h)

    # ---- 画面 ----------------------------------------------------------------
    def _build(self):
        pad = dict(padx=12, pady=3)
        soft_theme.header(self.root, "AviUtl エイリアス変換",
                          "初代 AviUtl の .exa / .exo を、AviUtl2 の .effect / .object に変換します。"
                          ).pack(fill="x", padx=12, pady=(10, 6))
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        ttk.Button(top, text="ファイルを追加", command=self.add_files).pack(side="left")
        ttk.Button(top, text="フォルダを追加", command=self.add_folder).pack(side="left", padx=4)
        ttk.Button(top, text="一覧をクリア", command=self.clear).pack(side="left")
        ttk.Button(top, text="処理済みを一覧から消す", command=self.remove_done).pack(side="left", padx=4)
        self.btn_run = ttk.Button(top, text="変換する", command=self.run, style="Accent.TButton")
        self.btn_run.pack(side="right")

        lf = ttk.LabelFrame(self.root, text="変換するファイル（ここに .exa / .exo やフォルダをドラッグ＆ドロップ。"
                                            "【処理済み】は次の変換で飛ばします。Del で一覧から削除）")
        lf.pack(fill="both", expand=False, **pad)
        self.lst = tk.Listbox(lf, height=6, selectmode="extended")
        self.lst.pack(fill="both", expand=True, padx=4, pady=4)
        self.lst.bind("<Delete>", lambda e: self.remove_selected())
        if HAS_DND:
            for w in (self.root, self.lst):
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", self.on_drop)

        of = ttk.LabelFrame(self.root, text="出力先")
        of.pack(fill="x", **pad)
        r1 = ttk.Frame(of)
        r1.pack(fill="x", padx=4, pady=2)
        ttk.Radiobutton(r1, text="指定フォルダ", value="folder", variable=self.v_out_mode).pack(side="left")
        ttk.Entry(r1, textvariable=self.v_out_dir).pack(side="left", fill="x", expand=True, padx=4)
        ttk.Button(r1, text="参照", command=lambda: self.pick_dir(self.v_out_dir)).pack(side="left")
        r2 = ttk.Frame(of)
        r2.pack(fill="x", padx=4, pady=2)
        ttk.Radiobutton(r2, text="変換元と同じフォルダ", value="same", variable=self.v_out_mode).pack(side="left")
        ttk.Checkbutton(r2, text="同名ファイルを上書き", variable=self.v_overwrite).pack(side="left", padx=16)
        ttk.Checkbutton(r2, text=".exa は常に .effect にする（オブジェクトのエイリアスもフィルタ部分だけ取り出す）",
                        variable=self.v_force_effect).pack(side="left", padx=8)

        sf = ttk.LabelFrame(self.root, text="スクリプトの参照先（項目の対応付けに使います）")
        sf.pack(fill="x", **pad)
        for label, var in (("初代 AviUtl フォルダ", self.v_av1),
                           ("AviUtl2 データ (ProgramData)", self.v_av2d),
                           ("AviUtl2 本体フォルダ", self.v_av2p)):
            r = ttk.Frame(sf)
            r.pack(fill="x", padx=4, pady=1)
            ttk.Label(r, text=label, width=28).pack(side="left")
            ttk.Entry(r, textvariable=var).pack(side="left", fill="x", expand=True, padx=4)
            ttk.Button(r, text="参照", command=lambda v=var: self.pick_dir(v)).pack(side="left")

        lg = ttk.LabelFrame(self.root, text="結果")
        lg.pack(fill="both", expand=True, **pad)
        self.txt = tk.Text(lg, height=6, wrap="none")
        sb = ttk.Scrollbar(lg, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt.pack(fill="both", expand=True)
        # 成功・注意・失敗（テーマの暖色になじむ色。見分けは付くまま）
        self.txt.tag_configure("warn", foreground=COLOR_WARN)
        self.txt.tag_configure("ok", foreground=COLOR_OK)
        self.txt.tag_configure("err", foreground=COLOR_ERR)
        if not HAS_DND:
            self.log("※ tkinterdnd2 が無いためドラッグ＆ドロップは使えません（pip install tkinterdnd2）", "warn")

    def log(self, msg, tag=None):
        self.txt.insert("end", msg + "\n", tag)
        self.txt.see("end")

    # ---- 操作 ----------------------------------------------------------------
    def pick_dir(self, var):
        d = filedialog.askdirectory(initialdir=var.get() or None)
        if d:
            var.set(os.path.normpath(d))

    def add_paths(self, paths):
        for f in collect(paths):
            f = os.path.normpath(f)
            if f not in self.files:
                self.files.append(f)
                self.lst.insert("end", f)

    def add_files(self):
        fs = filedialog.askopenfilenames(filetypes=[("AviUtl エイリアス/オブジェクト", "*.exa *.exo"),
                                                    ("すべて", "*.*")])
        self.add_paths(fs)

    def add_folder(self):
        d = filedialog.askdirectory()
        if d:
            self.add_paths([d])

    def on_drop(self, e):
        self.add_paths(self.root.tk.splitlist(e.data))

    def clear(self):
        self.files = []
        self.done.clear()
        self.lst.delete(0, "end")

    def remove_selected(self):
        for i in reversed(self.lst.curselection()):
            self.lst.delete(i)
            self.done.discard(self.files[i])
            del self.files[i]

    def remove_done(self):
        for i in reversed(range(len(self.files))):
            if self.files[i] in self.done:
                self.lst.delete(i)
                del self.files[i]
        self.done.clear()

    def mark_done(self, f):
        """一覧の表示を【処理済み】（灰色）にする。"""
        if f not in self.files:
            return
        self.done.add(f)
        i = self.files.index(f)
        self.lst.delete(i)
        self.lst.insert(i, "【処理済み】" + f)
        self.lst.itemconfig(i, foreground=soft_theme.MUTED)

    def save_cfg(self):
        self.cfg["settings"] = {
            "out_mode": self.v_out_mode.get(), "out_dir": self.v_out_dir.get(),
            "force_effect": "1" if self.v_force_effect.get() else "0",
            "overwrite": "1" if self.v_overwrite.get() else "0",
            "aviutl1_dir": self.v_av1.get(), "aviutl2_data": self.v_av2d.get(),
            "aviutl2_prog": self.v_av2p.get(),
        }
        with open(INI, "w", encoding="utf-8") as f:
            self.cfg.write(f)

    def run(self):
        if not self.files:
            messagebox.showinfo("変換", "変換するファイルを追加してください。")
            return
        if all(f in self.done for f in self.files):
            messagebox.showinfo("変換", "一覧のファイルはすべて処理済みです。\n"
                                "もう一度変換する場合は、一覧から消して追加し直してください。")
            return
        self.save_cfg()
        self.btn_run.state(["disabled"])
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        ui = lambda *a: self.root.after(0, lambda: self.log(*a))
        try:
            key = (self.v_av1.get(), self.v_av2d.get(), self.v_av2p.get())
            if self.converter is None or self.converter_key != key:
                ui("スクリプトを読み込んでいます…")
                self.converter = ac.Converter(*key)
                self.converter.index()
                self.converter_key = key
                ui("  初代 %d 件 / AviUtl2 %d 件のスクリプト定義を読み込みました" % (
                    len(self.converter.old_scripts), len(self.converter.new_scripts)))
            out_dir = self.v_out_dir.get() if self.v_out_mode.get() == "folder" else None
            if out_dir:
                os.makedirs(out_dir, exist_ok=True)
            ok = 0
            todo = [f for f in self.files if f not in self.done]
            skipped = len(self.files) - len(todo)
            for f in todo:
                try:
                    kind, text, logs = self.converter.convert_file(f, self.v_force_effect.get())
                    if not text.strip():
                        ui("× %s : 変換できる内容がありませんでした" % os.path.basename(f), "err")
                        continue
                    dst = ac.output_path(f, kind, out_dir)
                    if not self.v_overwrite.get():
                        dst = unique_path(dst)
                    ac.write_output(dst, text)
                    ok += 1
                    self.root.after(0, lambda f=f: self.mark_done(f))
                    ui("○ %s → %s" % (os.path.basename(f), dst), "ok")
                    for l in dict.fromkeys(logs):
                        ui("    ! " + l, "warn")
                except Exception as ex:  # 1件の失敗で止めない
                    ui("× %s : %s" % (os.path.basename(f), ex), "err")
            ui("完了：%d / %d 件を変換しました%s" % (
                ok, len(todo), "（処理済み %d 件は飛ばしました）" % skipped if skipped else ""))
        finally:
            self.root.after(0, lambda: self.btn_run.state(["!disabled"]))


def cli(paths):
    """コマンドライン（.bat へのドロップ）用：変換元と同じフォルダへ出力。"""
    c = ac.Converter()
    for f in collect(paths):
        kind, text, logs = c.convert_file(f)
        dst = unique_path(ac.output_path(f, kind))
        ac.write_output(dst, text)
        print("○ %s → %s" % (f, dst))
        for l in dict.fromkeys(logs):
            print("    ! " + l)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--cli":
        cli(sys.argv[2:])
        return
    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    soft_theme.apply(root)
    app = App(root)
    if len(sys.argv) > 1:
        app.add_paths(sys.argv[1:])
    root.mainloop()


if __name__ == "__main__":
    main()

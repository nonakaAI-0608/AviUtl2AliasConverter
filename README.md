# AviUtl2AliasConverter

初代 AviUtl のエイリアス・オブジェクトファイル（.exa / .exo）を、AviUtl2 の .effect / .object に変換する Windows 向け GUI ツールです。

## 必要なもの
- Windows 10 / 11
- Python 3.10 以降（python.org 版、Python Launcher を含める）
- （任意）ドラッグ＆ドロップ用の [tkinterdnd2](https://pypi.org/project/tkinterdnd2/)：`py -3 -m pip install -r requirements.txt`
- 初代 AviUtl と AviUtl2 がインストールされていること（スクリプトの項目の対応付けに、それぞれのスクリプトフォルダや AviUtl2 の設定ファイルを読みます）

## インストール
1. リリースの ZIP をダウンロードして展開するか、`git clone` します。
2. `起動.bat` をダブルクリックします。

## 使い方
1. ウィンドウに .exa / .exo またはフォルダをドラッグ＆ドロップ（または「ファイルを追加」「フォルダを追加」）。
2. 「変換する」を押すと、出力先（初期値 `C:\ProgramData\aviutl2\Alias\初代から変換`）に保存されます。
3. AviUtl2 を再起動すると、エイリアスの一覧に表示されます。

| 変換元 | 変換先 |
|---|---|
| フィルタだけの .exa（`[vo]` ヘッダなし） | .effect |
| オブジェクトの .exa（`[vo]` ヘッダあり） | .object |
| .exo（複数オブジェクト・中間点あり可） | .object |

自動で変換しきれなかった所（AviUtl2 版が無いスクリプト、プラグインのフィルタなど）は、結果欄に「!」付きで表示されます。
詳しくは [README.txt](README.txt) を参照してください。設定（`alias_converter.ini`）はフォルダ内に作られます。

## ライセンス
MIT License（[LICENSE](LICENSE)）

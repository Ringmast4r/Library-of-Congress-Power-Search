# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

project = Path(SPECPATH).resolve().parent
import sys
sys.path.insert(0, str(project / "src"))

wv_datas, wv_bins, wv_hidden = collect_all("webview")
pn_datas, pn_bins, pn_hidden = collect_all("pythonnet")
cl_datas, cl_bins, cl_hidden = collect_all("clr_loader")

datas = [
    (str(project / "public"), "public"),
    (str(project / "assets" / "app.ico"), "assets"),
    (str(project / "assets" / "app.png"), "assets"),
    (str(project / "assets" / "app-32.png"), "assets"),
    (str(project / "assets" / "globe-tile.ico"), "assets"),
]
# The owner's Congress.gov key, built into this local EXE only (local\ is in .gitignore).
key = project / "local" / "congress_api_key.txt"
if key.is_file():
    datas.append((str(key), "local"))

a = Analysis(
    [str(project / "packager" / "stub.py")],
    pathex=[str(project / "src")],
    binaries=wv_bins + pn_bins + cl_bins,
    datas=datas + wv_datas + pn_datas + cl_datas,
    hiddenimports=[
        "locsearch",
        "locsearch.__main__",
        "locsearch.config",
        "locsearch.congress",
        "locsearch.governor",
        "locsearch.loc",
        "locsearch.log",
        "locsearch.paths",
        "locsearch.server",
        "locsearch.shellutil",
        "locsearch.store",
        "locsearch.thumbs",
        "locsearch.tray",
        "locsearch.window",
        "sqlite3",
        "csv",
        "webbrowser",
        "webview",
        "pythonnet",
        "clr_loader",
        "clr",
        "bottle",
        "proxy_tools",
        "cffi",
    ]
    + wv_hidden
    + pn_hidden
    + cl_hidden,
    excludes=["tkinter.test", "pytest", "cv2", "numpy", "PIL"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="LOC-Power-Search",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(project / "assets" / "app.ico"),
    # company, product and version shown in Explorer's Properties; written by scripts/build_exe.py
    version=str(project / "build" / "version_info.txt"),
)

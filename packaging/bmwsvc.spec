# PyInstaller spec: builds a single-file windowed bmwsvc.exe
# Run from the repo root:  pyinstaller packaging/bmwsvc.spec
from PyInstaller.utils.hooks import collect_data_files

a = Analysis(
    ["launch.py"],
    pathex=["../src"],
    datas=collect_data_files("bmwsvc"),
    hiddenimports=["webview.platforms.edgechromium"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas,
    name="bmwsvc",
    console=False,          # no black console window
    icon="bmwsvc.ico",      # K-Tech "K" mark (taskbar, Explorer, Alt+Tab)
    upx=False,
)

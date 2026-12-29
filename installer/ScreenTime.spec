# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_all

spec_dir = os.path.abspath(SPECPATH)
root_dir = os.path.dirname(spec_dir)

datas = [
    (os.path.join(root_dir, 'ui'), 'ui'),
    (os.path.join(root_dir, 'app', 'icon.ico'), 'app'),
    (os.path.join(root_dir, 'app', 'icon.png'), 'app'),
]
binaries = []
hiddenimports = [
    'pystray._win32',
    'PIL._tkinter_finder',
    'win32gui',
    'win32con',
    'win32api',
    'win32ui',
    'win32process',
    'tkinter',
    'tkinter.ttk',
]

for pkg in ('webview', 'clr_loader', 'pythonnet', 'comtypes', 'certifi'):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(
    [os.path.join(root_dir, 'main.py')],
    pathex=[root_dir],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ScreenTime',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=False,
    version=os.path.join(spec_dir, 'version_info.txt'),
    icon=[os.path.join(root_dir, 'app', 'icon.ico')],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='ScreenTime',
)

# -*- mode: python ; coding: utf-8 -*-


import shutil
import sys
from pathlib import Path

mac = sys.platform == "darwin"

ffmpeg = shutil.which('ffmpeg')
if not ffmpeg:
    raise RuntimeError('A standalone FFmpeg executable is required for packaging')

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[(ffmpeg, '.')],
    datas=[
        ('build_assets/icon.ico', 'build_assets'),
        ('templates', 'templates'),
        ('static', 'static'),
        ('Credits.html', '.'),
    ],
    hiddenimports=['mac_keys', 'PyObjCTools.AppHelper'] if mac else [],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib','numpy','pandas','scipy','IPython','pytest','PyQt5','PyQt6','PySide6','PIL','torch','cv2'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Audio Player',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='build_assets/icon.icns' if mac else 'build_assets/icon.ico',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Audio Player',
)
if mac:
    app = BUNDLE(
        coll,
        name='Audio Player.app',
        icon='build_assets/icon.icns' if mac else 'build_assets/icon.ico',
        bundle_identifier='com.local.audio-player',
        info_plist={
            'CFBundleDisplayName': 'Audio Player',
            'CFBundleName': 'Audio Player',
            'CFBundleShortVersionString': '1.1.8',
            'CFBundleVersion': '118',
            'NSHumanReadableCopyright': '© 2026 Muse-King',
            'NSHighResolutionCapable': True,
        },
    )

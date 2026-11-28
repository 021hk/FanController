# -*- mode: python ; coding: utf-8 -*-
"""Fan Controller v3.0 - Lightweight PyInstaller spec"""

import os

block_cipher = None
hiddenimports = [
    'webview',
    'webview.platforms.edgechromium',
    'serial',
    'serial.tools.list_ports',
    'websocket',
]

datas = [
    ('web', 'web'),
]

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'test', 'unittest', 'pydoc', 'doctest',
              'distutils', 'setuptools', 'pip',
              'PyQt6', 'PyQt5', 'PySide6', 'PySide2',
              'clr', 'pythonnet'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='FanController',
    debug=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='FanController',
)

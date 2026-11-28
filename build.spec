# -*- mode: python ; coding: utf-8 -*-
"""Fan Controller v3.1 - pywebview + pythonnet (properly bundled)"""

import os
import sys
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

block_cipher = None

# CRITICAL: Include pythonnet and all its dependencies
hiddenimports = [
    'webview',
    'webview.platforms.edgechromium',
    'webview.platforms.winforms',
    'serial',
    'serial.tools.list_ports',
    'websocket',
    # pythonnet / clr modules
    'clr',
    'pythonnet',
    'System',
    'System.Windows.Forms',
    'System.Drawing',
    'clr_loader',
    'clr_loader.ffi',
    'clr_loader.ffi.coreclr',
    'clr_loader.ffi.mono',
    'clr_loader.ffi.netfx',
]

# Collect pythonnet data files
datas = [
    ('web', 'web'),
]
datas += collect_data_files('pythonnet')
datas += collect_data_files('clr_loader')
datas += collect_data_files('webview')

# Bundle LibreHardwareMonitor.exe + ALL its DLLs
for f in os.listdir('.'):
    if f.lower().endswith(('.exe', '.dll', '.config')):
        datas.append((f, '.'))

# Also collect submodules
hiddenimports += collect_submodules('pythonnet')
hiddenimports += collect_submodules('clr_loader')
hiddenimports += collect_submodules('webview')

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # DO NOT exclude clr or pythonnet!
    excludes=['tkinter', 'test', 'unittest', 'pydoc', 'doctest',
              'distutils', 'setuptools', 'pip',
              'PyQt6', 'PyQt5', 'PySide6', 'PySide2'],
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

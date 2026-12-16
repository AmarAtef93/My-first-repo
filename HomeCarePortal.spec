# -*- mode: python ; coding: utf-8 -*-
# Native (Qt) build: no web server, no browser engine, no HTML. The previous
# web-view build is kept as HomeCarePortal_web.spec.

import os

block_cipher = None

datas = [
    ('app_paths.py', '.'),
    ('app_icon.ico', '.'),
    ('native_ui/assets', 'native_ui/assets'),
]

# Source-only builds initialize an empty database on first launch. Release
# builds can supply the prepared demo and optional reference files.
for asset in ('dist/demo_alexandria_care.db', 'data/sample_process.json', 'data/sgh_staff_master.json'):
    if os.path.isfile(os.path.join(SPECPATH, asset)):
        datas.append((asset, 'data'))

hiddenimports = ['argon2', '_argon2_cffi_bindings', 'openpyxl']

a = Analysis(
    ['app_native.py'],
    pathex=['.'],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'webview', 'pythonnet', 'clr_loader', 'uvicorn', 'starlette', 'websockets', 'bottle', 'proxy_tools',
        # the old web UI / server and its AI helpers: the desktop app never loads them (G3, smaller attack surface)
        'web_app', 'ai_service', 'agent_cli', 'multi_agent_service', 'multi_agent_types', 'embeddings_service',
        'chart_importer', 'process_tools', 'fastapi', 'pydantic', 'pydantic_core', 'anyio', 'httpx', 'google',
        'matplotlib', 'scipy', 'tkinter', 'numpy', 'unittest', 'pydoc', 'pdb',
        'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebEngineQuick',
        'PySide6.QtQuick', 'PySide6.QtQml', 'PySide6.QtMultimedia', 'PySide6.Qt3DCore', 'PySide6.QtCharts',
        'PySide6.QtDataVisualization', 'PySide6.QtNetwork', 'PySide6.QtSql', 'PySide6.QtSvg',
        'PySide6.QtOpenGL', 'PySide6.QtPdf', 'PySide6.QtDesigner', 'PySide6.QtHelp', 'PySide6.QtTest',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='HomeCarePortal',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,  # native GUI application (no black terminal window)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='app_icon.ico',
    version='version_info.txt',
)

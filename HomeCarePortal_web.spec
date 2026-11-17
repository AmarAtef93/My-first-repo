# -*- mode: python ; coding: utf-8 -*-

import os
from PyInstaller.utils.hooks import collect_all

block_cipher = None

datas = [
    ('static', 'static'),
    ('app_paths.py', '.'),
    ('dist/demo_alexandria_care.db', 'data'),
    ('data/sample_process.json', 'data'),
    ('data/sgh_staff_master.json', 'data'),
    ('app_icon.ico', '.'),
]

if os.path.exists('SGH - Cairo _ Polices list.pdf'):
    datas.append(('SGH - Cairo _ Polices list.pdf', '.'))

binaries = []
hiddenimports = [
    'argon2',
    '_argon2_cffi_bindings',
    'uvicorn.logging',
    'uvicorn.loops',
    'uvicorn.loops.auto',
    'uvicorn.protocols',
    'uvicorn.protocols.http',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.websockets',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan',
    'uvicorn.lifespan.on',
    'starlette.routing',
    'starlette.responses',
    'starlette.staticfiles',
    'starlette.applications',
    'starlette.middleware',
    'starlette.middleware.gzip',
    'sqlite3',
    'pypdf',
    'pypdfium2',
    'PIL',
    'PIL.Image',
    'alexandria_router',
    'procedure_catalog',
    'process_tools',
    'ai_service',
    'embeddings_service',
    'db',
    'db_core',
    'db_policies',
    'db_visits',
    'db_audit',
    'db_requests',
    'hc_data_validator',
    'hc_report_exporter',
    'reports_queries',
    'sgh_master_catalog',
    'security_auth',
    'app_paths',
    'chart_importer',
    'agent_cli',
    'google.antigravity',
    'webview',
    'webview.platforms.winforms',
    'webview.platforms.edgechromium',
    'clr',
    'pythonnet',
    'clr_loader',
    'bottle',
    'proxy_tools',
]

for pkg in ('webview', 'pythonnet', 'clr_loader'):
    pkg_datas, pkg_binaries, pkg_hiddenimports = collect_all(pkg)
    datas.extend(pkg_datas)
    binaries.extend(pkg_binaries)
    hiddenimports.extend(pkg_hiddenimports)

a = Analysis(
    ['app_launcher.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'matplotlib',
        'scipy',
        'tkinter',
        'numpy',
        'PIL._avif',
        'PIL.ImageTk',
        'PIL.SpiderImagePlugin',
        'unittest',
        'pydoc',
        'pdb',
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
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # True native GUI application (no black terminal window)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='app_icon.ico',
    version='version_info.txt',
)

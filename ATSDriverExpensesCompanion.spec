# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['companion/ade_launcher.py'],
    pathex=['.'],
    binaries=[],
    datas=[('companion/probe_ui', 'companion/probe_ui'), ('companion/rules.example.json', 'companion'), ('companion/assets', 'companion/assets'), ('companion/data', 'companion/data')],
    hiddenimports=['companion.probe_dashboard', 'companion.ui_api', 'companion.desktop_ui', 'companion.cab_detect', 'companion.tachograph', 'companion.voice', 'companion.hotkey', 'companion.i18n', 'companion.save_fields', 'companion.accessories', 'companion.cabin_catalog', 'companion.autostart', 'companion.shortcut', 'companion.fleet', 'companion.economy', 'companion.needs', 'companion.instance', 'companion.cb_radio', 'companion.tts', 'companion.radio_fx', 'companion.cb_library', 'miniaudio', 'companion.save_editor_functional.editor'],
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
    a.binaries,
    a.datas,
    [],
    name='ATSDriverExpensesCompanion',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['companion/assets/icon.ico'],
)

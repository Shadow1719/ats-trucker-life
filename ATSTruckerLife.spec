# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, copy_metadata

_web_datas, _web_bins, _web_hidden = collect_all('webview')   # 0.73.80: the in-app WebView2 window (pywebview + edgechromium)
_clr_datas, _clr_bins, _clr_hidden = collect_all('clr_loader')

a = Analysis(
    ['companion/ade_launcher.py'],
    pathex=['.', 'tools/scs-defs'],
    binaries=_web_bins + _clr_bins,
    datas=[('companion/probe_ui', 'companion/probe_ui'), ('companion/rules.example.json', 'companion'), ('companion/assets', 'companion/assets'), ('companion/data', 'companion/data'), ('companion/web', 'companion/web')] + _web_datas + _clr_datas + copy_metadata('pywebview'),
    hiddenimports=['companion.probe_dashboard', 'companion.ui_api', 'companion.desktop_ui', 'companion.cab_detect', 'companion.tachograph', 'companion.voice', 'companion.hotkey', 'companion.i18n', 'companion.save_fields', 'companion.accessories', 'companion.cabin_catalog', 'companion.autostart', 'companion.shortcut', 'companion.fleet', 'companion.economy', 'companion.needs', 'companion.instance', 'companion.cb_radio', 'companion.radio_fx', 'companion.cb_library', 'companion.traffic', 'companion.inspection', 'companion.reactions', 'companion.region', 'miniaudio', 'companion.save_editor_functional.editor', 'hashfs', 'clr'] + _web_hidden + _clr_hidden,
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
    name='ATSTruckerLife',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['companion/assets/icon.ico'],
    version='version_info.txt',
)

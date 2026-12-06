# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for lichess-stat-grabber.

Build a single windowed executable with:

    uv run pyinstaller lichess-stat-grabber.spec

The result is written to ``dist/lichess-stat-grabber.exe`` (Windows).
"""

from PyInstaller.utils.hooks import collect_all

datas = [("templates", "templates"), ("static", "static")]
binaries = []
hiddenimports = [
    "gui",
    "server",
    "webapp",
    "monitor",
    "overlay",
    "config",
    "formatting",
    "lichess_client",
]

# Pull in the third-party packages that are easy for static analysis to miss
# (template files, package data, lazy imports).
for package in (
    "flask",
    "jinja2",
    "werkzeug",
    "click",
    "itsdangerous",
    "markupsafe",
    "blinker",
    "berserk",
    "requests",
    "certifi",
    "dateutil",
    "ndjson",
    "deprecated",
    "wrapt",
    "typing_extensions",
    "tzdata",
):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="lichess-stat-grabber",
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
)

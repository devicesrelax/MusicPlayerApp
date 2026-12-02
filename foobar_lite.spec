# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for FoobarLite (--onedir bundle with .exe + .dll libraries)."""

from PyInstaller.utils.hooks import collect_dynamic_libs

av_binaries = collect_dynamic_libs("av")
sd_binaries = collect_dynamic_libs("_sounddevice_data")

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=av_binaries + sd_binaries,
    datas=[("assets", "assets")],
    hiddenimports=["av", "sounddevice", "mutagen", "numpy"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PySide6.QtWebEngine",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.QtMultimedia",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "tkinter",
        "pytest",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FoobarLite",
    icon="assets/app_icon.ico",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="FoobarLite",
)

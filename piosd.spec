# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec used by the build workflow on Windows, macOS, and Linux.

Produces a one-folder bundle (PyInstaller's COLLECT) named ``PiOSD``. On macOS
a .app bundle is wrapped around it. Hidden imports cover pymavlink dialect
modules that are loaded by string at runtime.
"""
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

hiddenimports = []
hiddenimports += collect_submodules("pymavlink.dialects")
hiddenimports += collect_submodules("pymavlink.dialects.v20")
hiddenimports += collect_submodules("pymavlink.dialects.v10")

datas = []
datas += collect_data_files("pymavlink", includes=["**/*.xml"])
# Ship the built-in OSD element icons inside the bundle so the resolver
# (piosd/osd/registry.py) finds them at runtime.
datas += [("piosd/icons/*.png", "piosd/icons")]
# Seed Default.layout — loaded on first launch when no config exists yet.
datas += [("piosd/Default.layout", "piosd")]

a = Analysis(
    ["run.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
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
    name="PiOSD",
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
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="PiOSD",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="PiOSD.app",
        icon=None,
        bundle_identifier="com.adib.piosd",
        info_plist={
            "NSCameraUsageDescription": (
                "PiOSD needs camera access for the live video feed."
            ),
            "NSHighResolutionCapable": True,
            "CFBundleShortVersionString": "0.1.0",
        },
    )

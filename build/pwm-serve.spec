# -*- mode: python ; coding: utf-8 -*-
"""独立打包常驻票据服务：pyinstaller build/pwm-serve.spec

产出 dist/PwmVaultServe/PwmVaultServe.exe（目录版）。
只装 47851 通道要用的 pwm 模块，不装 GUI / Qt / OCR，启动快、体积小。
"""
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))          # noqa: F821
APP = os.path.join(ROOT, "app")
PKG = os.path.join(ROOT, "PwmVault")

a = Analysis(                                                  # noqa: F821
    [os.path.join(ROOT, "serve_main.py")],
    pathex=[ROOT, PKG],
    binaries=[],
    datas=[],
    hiddenimports=[
        "pwm", "pwm.cli", "pwm.service", "pwm.vault", "pwm.tickets",
        "pwm.inject", "pwm.autotype", "pwm.matcher", "pwm.policy",
        "pwm.audit", "pwm.format", "pwm.docids", "pwm.client",
        "pwm.keyhost", "pwm.host_unlock", "pwm.totp", "pwm.link",
        "pwm.discover",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "PySide6", "winrt", "pwm.mcp_server",
              "pwm.agentserve", "pwm.agentcli"],
    noarchive=False,
)

pyz = PYZ(a.pure)                                              # noqa: F821

exe = EXE(                                                     # noqa: F821
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="PwmVaultServe",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,                    # 常驻服务，不要黑框
    disable_windowed_traceback=True,
    version=os.path.join(ROOT, "build", "version_info.txt")
    if os.path.isfile(os.path.join(ROOT, "build", "version_info.txt")) else None,
)

coll = COLLECT(                                                # noqa: F821
    exe, a.binaries, a.datas,
    strip=False, upx=False,
    name="PwmVaultServe",
)

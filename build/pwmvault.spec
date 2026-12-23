# -*- mode: python ; coding: utf-8 -*-
"""打包脚本：pyinstaller build/pwmvault.spec

产出 dist/PwmVault/PwmVault.exe（目录版，启动快、杀软误报少）。
便携：在 exe 旁边放一个空文件 portable.txt，库与备份就存在 exe 同级 data 目录里。
"""
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))          # noqa: F821 注入变量
APP = os.path.join(ROOT, "app")
PKG = os.path.join(ROOT, "PwmVault")

a = Analysis(                                                  # noqa: F821
    [os.path.join(APP, "main.py")],
    pathex=[APP, PKG],
    binaries=[],
    datas=[
        (os.path.join(ROOT, "textures"), "textures"),
        (os.path.join(ROOT, "build", "pwm.ico"), "."),
        (os.path.join(ROOT, "build", "icon-256.png"), "."),
    ],
    hiddenimports=[
        "pwm", "pwm.vault", "pwm.format", "pwm.service", "pwm.matcher", "pwm.cli",
        "pwm.docids",
        "ui_theme", "ui_widgets", "ui_tex", "shell", "expiry", "integrity",
        "demo_lib", "totp", "version", "applog", "importer", "native_host",
        "bridge", "native_install", "extinfo",
        "screen_lock", "screen_list", "screen_edit", "screen_settings",
        "screen_master", "screen_io", "screen_trash", "screen_history",
        "screen_audit", "screen_backup", "screen_sync", "lan_sync",
        # s8：证件 / 照片 / 识别 / 文件加密
        "doc_types", "doc_rows", "photos", "photo_widgets", "ocr_extract",
        "filecrypt", "screen_files", "screen_ocr_confirm",
        # lang_en.py 里是 __import__ 动态合并的，静态分析看不见
        "lang_en_docui", "lang_en_doclist", "lang_en_photos", "lang_en_ocr",
        "lang_en_filecrypt", "lang_en_settings", "lang_en_files",
        # 本机离线 OCR（Windows.Media.Ocr）；没装 winrt 的运行库里这些会 Missing，
        # ocr_extract.available() 会自己吞掉并提示「本机不支持自动识别」
        "winrt.windows.media.ocr", "winrt.windows.storage",
        "winrt.windows.storage.streams", "winrt.windows.graphics.imaging",
        "winrt.windows.globalization", "winrt.windows.foundation",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
              "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore",
              "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization"],
    noarchive=False,
)

pyz = PYZ(a.pure)                                              # noqa: F821

exe = EXE(                                                     # noqa: F821
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="PwmVault",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,                    # 不要黑框
    disable_windowed_traceback=False,
    icon=os.path.join(ROOT, "build", "pwm.ico"),
    version=os.path.join(ROOT, "build", "version_info.txt"),
)

coll = COLLECT(                                                # noqa: F821
    exe, a.binaries, a.datas,
    strip=False, upx=False,
    name="PwmVault",
)

"""把「密码保险柜」注册成浏览器的本机桥（native messaging host）。

注册 = 两件事：
1. 在 %LOCALAPPDATA%\\PwmVault\\native\\ 写一份 com.pwmvault.bridge.json，
   内容是「谁可以调我」和「我的 exe 在哪」；
2. 在 HKCU 里给 Chrome / Edge / Chromium 各挂一个同名键，指向那份 json。

只用 HKCU（当前用户），不碰 HKLM，不需要管理员。卸载时 --unregister 删干净。

命令行：
    python native_install.py --register            # 用当前这个程序当宿主
    python native_install.py --register --exe D:\\...\\PwmVault.exe
    python native_install.py --status
    python native_install.py --unregister
"""
from __future__ import annotations

import argparse
import json
import os
import sys

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from extinfo import EXT_ID, HOST_NAME  # noqa: E402

BROWSER_KEYS = [
    r"Software\Google\Chrome\NativeMessagingHosts",
    r"Software\Microsoft\Edge\NativeMessagingHosts",
    r"Software\Chromium\NativeMessagingHosts",
]


def native_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PwmVault", "native")


def manifest_path() -> str:
    return os.path.join(native_dir(), HOST_NAME + ".json")


def _host_path(exe: str | None) -> str:
    """宿主可执行文件：打包后用 exe 自己；源码跑时套一个 .bat 转一次。"""
    if exe:
        return os.path.abspath(exe)
    if getattr(sys, "frozen", False):
        return os.path.abspath(sys.executable)
    app_dir = os.path.dirname(os.path.abspath(__file__))
    bat = os.path.join(native_dir(), "native_host_dev.bat")
    os.makedirs(native_dir(), exist_ok=True)
    with open(bat, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write("@echo off\r\n")
        fh.write(f'"{sys.executable}" "{os.path.join(app_dir, "native_host.py")}" %*\r\n')
    return bat


def write_manifest(host: str) -> str:
    os.makedirs(native_dir(), exist_ok=True)
    data = {
        "name": HOST_NAME,
        "description": "密码保险柜 本机桥（只在本机命名管道上答站点匹配，不联网）",
        "path": host,
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{EXT_ID}/"],
    }
    path = manifest_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    return path


def register(exe: str | None = None) -> int:
    import winreg

    host = _host_path(exe)
    if not os.path.exists(host):
        print(f"[err] 宿主不存在：{host}")
        return 2
    path = write_manifest(host)

    done, skipped = [], []
    for base in BROWSER_KEYS:
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, base + "\\" + HOST_NAME,
                                    0, winreg.KEY_WRITE) as k:
                winreg.SetValueEx(k, None, 0, winreg.REG_SZ, path)
            done.append(base.split("\\")[1])
        except OSError as exc:
            skipped.append(f"{base}: {exc}")

    print("宿主：", host)
    print("清单：", path)
    print("已挂：", ", ".join(done) or "（一个都没挂上）")
    if skipped:
        print("跳过：", "; ".join(skipped))
    print("扩展 ID：", EXT_ID)
    print("（扩展没装的话，先按 docs\\浏览器自动填充.md 把 ext\\browser 加载进去）")
    return 0 if done else 1


def unregister() -> int:
    import winreg

    gone = []
    for base in BROWSER_KEYS:
        full = base + "\\" + HOST_NAME
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, full)
            gone.append(base.split("\\")[1])
        except FileNotFoundError:
            pass
        except OSError as exc:
            print(f"[warn] {full}: {exc}")
    try:
        os.remove(manifest_path())
    except FileNotFoundError:
        pass
    print("已注销：", ", ".join(gone) or "（本来就没注册）")
    return 0


def status() -> int:
    import winreg

    print("清单文件：", manifest_path(), "存在" if os.path.exists(manifest_path()) else "（没有）")
    if os.path.exists(manifest_path()):
        with open(manifest_path(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        print("  宿主：", data.get("path"))
        print("  允许：", ", ".join(data.get("allowed_origins") or []))
        host = data.get("path") or ""
        print("  宿主存在：", os.path.exists(host))
    for base in BROWSER_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + "\\" + HOST_NAME) as k:
                val, _ = winreg.QueryValueEx(k, None)
            print(f"{base.split(chr(92))[1]:9s} 已注册 → {val}")
        except FileNotFoundError:
            print(f"{base.split(chr(92))[1]:9s} 未注册")
    print("期望扩展 ID：", EXT_ID)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--register", action="store_true")
    ap.add_argument("--unregister", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--exe", default=None)
    ns = ap.parse_args(argv)
    if ns.unregister:
        return unregister()
    if ns.status:
        return status()
    if ns.register:
        return register(ns.exe)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

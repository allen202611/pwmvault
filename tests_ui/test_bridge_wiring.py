"""浏览器桥的接线契约：程序、扩展、安装器三边口径一致。

桥走本机回环 HTTP 之后不再注册原生消息宿主，所以这里检查的是：
注册表里没有残留、扩展清单的权限与回环地址对得上、两端端口和标记头一致、
安装器只清旧注册项不再新写。

用法：python tests_ui/test_bridge_wiring.py
"""
from __future__ import annotations

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
sys.path.insert(0, APP)

from extinfo import HOST_NAME  # noqa: E402


def check(name, cond, extra=""):
    print(("  [ ok] " if cond else "  [FAIL] ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        raise SystemExit(f"失败：{name}")


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def reg_value(browser: str) -> str:
    import winreg

    key = rf"Software\{browser}\NativeMessagingHosts\{HOST_NAME}"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, None)[0]
    except FileNotFoundError:
        return ""


print("\n[1 注册表里不该有原生消息宿主（老版本残留允许存在，但不能指向空文件）]")
for b in ("Google\\Chrome", "Microsoft\\Edge", "Chromium"):
    v = reg_value(b)
    check(f"{b} 干净或残项有效", (not v) or os.path.exists(v), v or "未注册")


print("\n[2 扩展清单：走回环 HTTP，权限最小]")
ext = os.path.join(ROOT, "ext", "browser")
for f in ("manifest.json", "background.js", "popup.html", "popup.js",
          "icon-16.png", "icon-48.png", "icon-128.png"):
    check(f, os.path.exists(os.path.join(ext, f)))
em = json.loads(read(os.path.join(ext, "manifest.json")))
check("manifest_version = 3", em.get("manifest_version") == 3, em.get("manifest_version"))
check("固定 key（ID 才不会变）", bool(em.get("key")), (em.get("key") or "")[:20])
check("不再要 nativeMessaging", "nativeMessaging" not in (em.get("permissions") or []),
      em.get("permissions"))
check("权限只要 activeTab/scripting",
      sorted(em.get("permissions") or []) == ["activeTab", "scripting"], em.get("permissions"))
check("host_permissions 只给回环",
      em.get("host_permissions") == ["http://127.0.0.1/*"], em.get("host_permissions"))
sys.path.insert(0, APP)
from version import VERSION  # noqa: E402

check("扩展版本跟程序一致", em.get("version") == VERSION, f"{em.get('version')} vs {VERSION}")


print("\n[3 两端端口与标记头一致]")
js = read(os.path.join(ext, "background.js"))
py = read(os.path.join(APP, "bridge_http.py"))
js_ports = [int(n) for n in re.search(r"const PORTS = \[([^\]]+)\]", js).group(1).split(",")]
py_ports = [int(n) for n in re.search(r"DEFAULT_PORTS = \(([^)]+)\)", py).group(1).split(",")]
check("端口表一致", js_ports == py_ports, f"{js_ports} vs {py_ports}")
js_marker = re.search(r'const MARKER = "([^"]+)"', js).group(1)
py_marker = re.search(r'REQUIRE_HEADER = "([^"]+)"', py).group(1)
check("标记头一致", js_marker == py_marker, f"{js_marker} vs {py_marker}")
check("扩展不再用 connectNative", "connectNative" not in js)
check("扩展改走 fetch", "fetch(" in js)
check("扩展只打回环地址", "127.0.0.1" in js and "localhost" not in js)


print("\n[4 安装器：只清旧注册项，不再新写]")
setup = read(os.path.join(ROOT, "installer", "setup.py"))
check("调 unregister-bridge", "--unregister-bridge" in setup)
check("不再调 register-bridge", "--register-bridge" not in setup)
check("文案提到清理旧版本", "清理旧版本" in setup)


print("\n全部通过")

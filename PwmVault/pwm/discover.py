# -*- coding: utf-8 -*-
"""自动找巧手（Mindreach）：不让人手填路径。

为什么要这个
------------
保险柜和巧手是靠 ``<巧手根>\\data\\vaultkey\\`` 这层文件协议说话的，原来只认
环境变量和两个写死的目录（``C:\\Apps\\Mindreach``）。巧手装在别处、或者用户
挪了盘，联动就断——而我们的目标是"除了输主密码，其余全自动"。

探测顺序（先验后省，先准后宽）
------------------------------
1. 显式配置 / 环境变量（``MINDREACH_ROOT``、``MINDREACH_KEYHOST_REQ``）
2. 巧手后台服务 ``MindreachAgent`` 的 ImagePath（LocalSystem 服务，最权威）
3. 正在跑的巧手进程（按 exe 名 + 从 exe 目录向上找项目根）
4. 注册表卸载项（DisplayName 含 Mindreach / 巧手）
5. 常见安装目录兜底

判定一个目录"是巧手根"的条件：里面有 ``dp\\service_host.py``、或
``dp\\vaultkey.py``、或 ``data\\vaultkey``、或 ``Mindreach.exe`` 之一。
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
from ctypes import wintypes
from pathlib import Path

SERVICE_NAME = "MindreachAgent"

# 判断"这是巧手根"的标记文件（相对根）
_ROOT_MARKERS = (
    r"dp\service_host.py",
    r"dp\vaultkey.py",
    r"data\vaultkey",
    "Mindreach.exe",
    "巧手.exe",
)

# 兜底目录（按可能性排序）
_COMMON_ROOTS = (
    r"C:\Apps\Mindreach",
    r"C:\Apps\巧手",
    r"C:\Program Files\Mindreach",
    r"C:\Program Files (x86)\Mindreach",
    r"D:\Apps\Mindreach",
)

_MAX_UP = 6      # 从 exe 目录向上最多找 6 层


# --------------------------------------------------------------- 基本判定
def looks_like_root(p: str | os.PathLike) -> bool:
    """目录里有没有巧手的东西。"""
    try:
        base = Path(p)
    except Exception:
        return False
    if not base.is_dir():
        return False
    for mk in _ROOT_MARKERS:
        if (base / mk).exists():
            return True
    return False


def root_from_exe(exe: str) -> str | None:
    """从 exe 路径向上找巧手根（巧手跑在自己的 venv / 子目录里很常见）。"""
    if not exe:
        return None
    p = Path(exe)
    cur = p.parent
    for _ in range(_MAX_UP):
        if looks_like_root(cur):
            return str(cur)
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


# --------------------------------------------------------------- 1. 配置
def _from_env() -> tuple[str | None, str]:
    for name in ("MINDREACH_ROOT", "DESKPILOT_ROOT"):
        raw = (os.environ.get(name) or "").strip()
        if raw and looks_like_root(raw):
            return str(Path(raw)), f"env:{name}"
    # 只给了请求目录时，按 <根>\data\vaultkey 反推
    req = (os.environ.get("MINDREACH_KEYHOST_REQ") or "").strip()
    if req:
        p = Path(req)
        if p.name.lower() == "vaultkey" and p.parent.name.lower() == "data":
            root = p.parent.parent
            if looks_like_root(root):
                return str(root), "env:MINDREACH_KEYHOST_REQ"
    return None, ""


# --------------------------------------------------------------- 2. 服务
def _service_image_path(name: str = SERVICE_NAME) -> str:
    try:
        import winreg

        key = rf"SYSTEM\CurrentControlSet\Services\{name}"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0,
                            winreg.KEY_READ | 0x100) as k:
            val = str(winreg.QueryValueEx(k, "ImagePath")[0] or "")
        return val.strip()
    except Exception:
        return ""


def _exe_from_cmdline(cmd: str) -> str:
    """从 ImagePath 里抠出可执行文件路径。"""
    cmd = cmd.strip()
    if not cmd:
        return ""
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return cmd[1:end] if end > 0 else ""
    # 没有引号：取到 .exe 为止（路径里可能带空格，只能按扩展名切）
    m = re.match(r"(?i)^(.+?\.exe)\b", cmd)
    if m:
        return m.group(1)
    return cmd.split(" ")[0]


def _from_service() -> tuple[str | None, str]:
    raw = _service_image_path()
    if not raw:
        return None, ""
    exe = _exe_from_cmdline(raw)
    root = root_from_exe(exe)
    if root:
        return root, "service:ImagePath"
    # ImagePath 里直接写了绝对路径的 dp\service_host.py，也能反推
    m = re.search(r"(?i)([A-Z]:\\[^\"]*?)\\dp\\service_host\.py", raw)
    if m:
        root = m.group(1)
        if looks_like_root(root):
            return root, "service:abs-path"
    return None, ""


def service_state(name: str = SERVICE_NAME) -> str:
    """服务状态：running / stopped / absent（读注册表，不调 SC）。"""
    try:
        import winreg

        key = rf"SYSTEM\CurrentControlSet\Services\{name}"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0,
                            winreg.KEY_READ | 0x100) as k:
            winreg.QueryValueEx(k, "ImagePath")
    except Exception:
        return "absent"
    try:
        out = subprocess.run(["sc.exe", "query", name], capture_output=True,
                             timeout=6, text=True, encoding="mbcs", errors="ignore")
        txt = (out.stdout or "").upper()
        if "RUNNING" in txt:
            return "running"
        if "STOPPED" in txt:
            return "stopped"
        if "STOP_PENDING" in txt or "START_PENDING" in txt:
            return "pending"
    except Exception:
        pass
    return "unknown"


# --------------------------------------------------------------- 3. 进程
_PROC_QUERY_LIMITED = 0x1000
_k32 = ctypes.windll.kernel32 if os.name == "nt" else None


def _list_process_paths() -> list[str]:
    """枚举所有进程的 exe 完整路径（拿不到权限的跳过）。"""
    if os.name != "nt":
        return []
    out: list[str] = []
    try:
        arr = (wintypes.DWORD * 4096)()
        used = wintypes.DWORD()
        if not _k32.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(used)):
            return []
        n = used.value // ctypes.sizeof(wintypes.DWORD)
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        for i in range(n):
            pid = arr[i]
            if not pid:
                continue
            h = _k32.OpenProcess(_PROC_QUERY_LIMITED, False, pid)
            if not h:
                continue
            try:
                size.value = 1024
                if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    out.append(buf.value)
            finally:
                _k32.CloseHandle(h)
    except Exception:
        return out
    return out


_PROC_HINTS = ("mindreach", "qiaoshou", "巧手", "deskpilot")


def _from_process() -> tuple[str | None, str]:
    seen = set()
    for exe in _list_process_paths():
        low = exe.lower()
        if not any(h in low for h in _PROC_HINTS):
            continue
        d = str(Path(exe).parent)
        if d in seen:
            continue
        seen.add(d)
        root = root_from_exe(exe)
        if root:
            return root, f"process:{Path(exe).name}"
    return None, ""


# --------------------------------------------------------------- 4. 注册表
def _from_uninstall() -> tuple[str | None, str]:
    if os.name != "nt":
        return None, ""
    try:
        import winreg
    except Exception:
        return None, ""
    roots = [
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, base in roots:
        try:
            with winreg.OpenKey(hive, base, 0, winreg.KEY_READ | 0x100) as k:
                sub = winreg.QueryInfoKey(k)[0]
                for i in range(sub):
                    try:
                        name = winreg.EnumKey(k, i)
                        with winreg.OpenKey(k, name, 0, winreg.KEY_READ | 0x100) as sk:
                            disp = str(winreg.QueryValueEx(sk, "DisplayName")[0] or "")
                            if not any(h in disp.lower() for h in ("mindreach", "巧手")):
                                continue
                            for field in ("InstallLocation", "DisplayIcon",
                                          "UninstallString"):
                                try:
                                    raw = str(winreg.QueryValueEx(sk, field)[0] or "")
                                except Exception:
                                    continue
                                cand = _exe_from_cmdline(raw)
                                root = root_from_exe(cand) or (
                                    cand if looks_like_root(cand) else None)
                                if root:
                                    return root, f"registry:{name}"
                    except Exception:
                        continue
        except Exception:
            continue
    return None, ""


# --------------------------------------------------------------- 5. 兜底
def _from_common() -> tuple[str | None, str]:
    cands = list(_COMMON_ROOTS)
    lad = os.environ.get("LOCALAPPDATA") or ""
    if lad:
        cands.insert(1, os.path.join(lad, "Programs", "Mindreach"))
        cands.insert(2, os.path.join(lad, "Programs", "巧手"))
    for c in cands:
        if looks_like_root(c):
            return str(Path(c)), "common-path"
    return None, ""


# --------------------------------------------------------------- 对外
def find_root(cfg: dict | None = None) -> tuple[str | None, str]:
    """返回 (巧手根, 依据)。找不到返回 (None, "")。"""
    cfg = cfg or {}
    explicit = str(cfg.get("root") or cfg.get("dir") or "").strip()
    if explicit:
        p = Path(explicit)
        # 传进来可能是请求目录本身
        if p.name.lower() == "vaultkey" and p.parent.name.lower() == "data":
            p = p.parent.parent
        if looks_like_root(p):
            return str(p), "config"

    for probe in (_from_env, _from_service, _from_process, _from_uninstall, _from_common):
        root, how = probe()
        if root:
            return root, how
    return None, ""


def vaultkey_dir(root: str) -> str:
    return os.path.join(root, "data", "vaultkey")


def probe(cfg: dict | None = None) -> dict:
    """一键联动前的一次性体检：结论够用，不抛异常。"""
    root, how = find_root(cfg)
    info = {
        "ok": bool(root),
        "root": root or "",
        "how": how,
        "service": service_state(),
        "vaultkeyDir": vaultkey_dir(root) if root else "",
        "vaultkeyReady": False,
        "canLink": False,
        "reason": "",
    }
    if not root:
        info["reason"] = "没找到巧手的安装目录"
        return info
    vd = Path(info["vaultkeyDir"])
    info["vaultkeyReady"] = vd.is_dir()
    if info["service"] not in ("running", "pending"):
        info["reason"] = {
            "stopped": "巧手后台服务没在跑，先去启动巧手",
            "absent": "没装巧手的后台服务（可能装的是商店精简版）",
        }.get(info["service"], "服务状态不明，先启动巧手再试")
        return info
    info["canLink"] = True
    return info


if __name__ == "__main__":       # 手工排查用
    print(json.dumps(probe(), ensure_ascii=False, indent=2))

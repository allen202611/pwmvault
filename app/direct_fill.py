"""把账号 / 密码直接「打」进当前前台窗口的输入框。

为什么不用自动填充注入：
    读别的进程的输入框、往里面塞值，等于调试/注入别人的程序 —— 杀软必报，
    商店审核也过不去。这里退一步：只发按键，就像用户自己敲一样。
    目标程序看到的是一串普通键入，不涉及读内存、不涉及钩子。

能做什么：
    - 浏览器登录页（扩展没装 / 装不上的浏览器）
    - QQ、微信、各种客户端的登录框
    - 任何光标停在输入框里的地方

不能做什么：
    - 猜哪个框是密码框（所以先打账号、Tab、再打密码，顺序固定）
    - 后台窗口（必须是当前前台窗口）

对外只有三个函数：type_text / press_tab / fill。
"""

from __future__ import annotations

import ctypes
import time

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
INPUT_KEYBOARD = 1
VK_TAB = 0x09

_ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", _ULONG_PTR)]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("dwExtraInfo", _ULONG_PTR)]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong), ("wParamL", ctypes.c_ushort),
                ("wParamH", ctypes.c_ushort)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("u", _INPUTUNION)]


def _send(*events: _INPUT) -> None:
    n = len(events)
    arr = (_INPUT * n)(*events)
    ctypes.windll.user32.SendInput(n, ctypes.byref(arr), ctypes.sizeof(_INPUT))


def _unicode_event(ch: str, up: bool) -> _INPUT:
    ev = _INPUT()
    ev.type = INPUT_KEYBOARD
    ev.u.ki.wVk = 0
    ev.u.ki.wScan = ord(ch)
    ev.u.ki.dwFlags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if up else 0)
    ev.u.ki.time = 0
    ev.u.ki.dwExtraInfo = 0
    return ev


def _vk_event(vk: int, up: bool) -> _INPUT:
    ev = _INPUT()
    ev.type = INPUT_KEYBOARD
    ev.u.ki.wVk = vk
    ev.u.ki.wScan = 0
    ev.u.ki.dwFlags = KEYEVENTF_KEYUP if up else 0
    ev.u.ki.time = 0
    ev.u.ki.dwExtraInfo = 0
    return ev


def type_text(text: str) -> bool:
    """逐字键入（走 UNICODE 通道，中文、符号、emoji 都能打）。"""
    if not text:
        return True
    try:
        for ch in text:
            if ch == "\n":
                _send(_vk_event(0x0D, False), _vk_event(0x0D, True))
            elif ch == "\t":
                _send(_vk_event(VK_TAB, False), _vk_event(VK_TAB, True))
            else:
                _send(_unicode_event(ch, False), _unicode_event(ch, True))
            time.sleep(0.006)
        return True
    except Exception:
        return False


def press_tab() -> None:
    try:
        _send(_vk_event(VK_TAB, False), _vk_event(VK_TAB, True))
    except Exception:
        pass


def fill(account: str = "", password: str = "", tab_between: bool = True) -> bool:
    """账号 → Tab → 密码。任一段为空就跳过，光有密码也能用。"""
    ok = True
    if account:
        ok = type_text(account) and ok
        if password and tab_between:
            time.sleep(0.04)
            press_tab()
            time.sleep(0.12)
    if password:
        ok = type_text(password) and ok
    return ok

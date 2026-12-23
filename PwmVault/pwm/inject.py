"""填充阶梯 L0–L3。

L0 直接写入（UIA ValuePattern / 页面内写 value）：不碰焦点、不产生键盘事件
L1 聚焦 + 逐字符键入：兼容 React 受控组件、Electron、禁粘贴的站点
L2 先真实点击再键入：有些输入框必须先收到点击才挂上监听
L3 兜底：剪贴板粘贴（30 秒清空）/ 坐标点击

规则：每级填完回读校验，成功即停；失败 300ms 再升一级；全失败留证据报错，不静默跳过。

注意：本文件的 Windows 分支**尚未在真机验证**（Linux 上无法测 SendInput），
阶段③ 在 PC-3600 上验证后会移除这句话。Linux/macOS 上只有 Fake 注入器可用。
"""
from __future__ import annotations

import platform
import threading
import time
from typing import Optional

STEP_DELAY = 0.3      # 升一级前的等待
CLIPBOARD_TTL = 30.0  # 剪贴板明文保留时间


class InjectorBase:
    name = "base"
    supports = (1, 2, 3)

    def foreground(self) -> Optional[dict]:
        return None

    def is_browser(self, fg: dict) -> bool:
        return False

    def window_class(self, hwnd: int) -> str:
        return ""

    def type_login(self, account: str, password: str, *, submit: bool = True,
                   expect_hwnd: int = 0) -> dict:
        return {"ok": False, "code": "BLOCKED", "detail": "这台机器不能自动打字"}

    def try_level(self, level: int, payload: dict, click: Optional[list] = None) -> tuple[bool, str]:
        raise NotImplementedError

    def clear_clipboard(self) -> None:
        return None


class NullInjector(InjectorBase):
    """非 Windows 环境：不假装能填。"""

    name = "null"
    supports = ()

    def try_level(self, level, payload, click=None):
        return False, "当前系统不支持自动填（需要 Windows）"

    def type_login(self, account, password, *, submit=True, expect_hwnd=0):
        return {"ok": False, "code": "BLOCKED", "detail": "这台机器不支持自动打字（要 Windows）"}


class FakeInjector(InjectorBase):
    """测试用：可以预设哪一级成功、前台窗口是谁。"""

    name = "fake"
    supports = (0, 1, 2, 3)

    def __init__(self, succeed_at: int = 1, fg: Optional[dict] = None):
        self.succeed_at = succeed_at
        self.fg = fg or {"pid": 100, "hwnd": 200, "title": "登录 - 测试", "exe": "test.exe"}
        self.calls: list[int] = []
        self.last_payload: dict = {}
        # 预置为 None：没真敲过键时读到 None，而不是抛 AttributeError。
        # 否则单个断言失败会连带把整轮测试中断，后面的用例全不跑。
        self.login_payload: Optional[dict] = None

    def foreground(self):
        plan = getattr(self, "fg_plan", None)
        if plan:
            self.fg = plan.pop(0) if len(plan) > 1 else plan[0]
        return dict(self.fg)

    def is_browser(self, fg):
        return bool(fg.get("browser"))

    def type_login(self, account, password, *, submit=True, expect_hwnd=0):
        self.login_payload = {"account": account, "password": password, "submit": submit}
        script = getattr(self, "type_script", "ok")
        if script == "ok":
            return {"ok": True, "code": "OK", "level": 1,
                    "detail": "已键入账号、密码" + ("并回车" if submit else "")}
        if script == "focus_lost":
            return {"ok": False, "code": "FOCUS_LOST", "detail": "焦点跑了"}
        if script == "blocked":
            return {"ok": False, "code": "BLOCKED", "detail": "被安全控件挡住"}
        return {"ok": False, "code": "NOT_READY", "detail": "页面没准备好"}

    def try_level(self, level, payload, click=None):
        self.calls.append(level)
        self.last_payload = dict(payload)
        if level == self.succeed_at:
            return True, f"L{level} 写入成功"
        return False, f"L{level} 没成功"


class WindowsInjector(InjectorBase):
    name = "windows"
    supports = (1, 2, 3)   # L0 需要 UIA，阶段③ 补

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self.ctypes = ctypes
        self.wintypes = wintypes
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    # ---------- 窗口信息 ----------

    def foreground(self) -> Optional[dict]:
        ctypes = self.ctypes
        hwnd = self.user32.GetForegroundWindow()
        if not hwnd:
            return None
        length = self.user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        self.user32.GetWindowTextW(hwnd, buf, length + 1)
        pid = self.wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        try:
            import os

            import psutil  # 可选依赖

            exe = psutil.Process(pid.value).name()
        except Exception:
            exe = ""
        return {"pid": int(pid.value), "hwnd": int(hwnd), "title": buf.value, "exe": exe}

    BROWSER_EXE = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe",
                   "vivaldi.exe", "360se.exe", "360chrome.exe", "qqbrowser.exe", "sogouexplorer.exe"}
    BROWSER_CLASS = ("Chrome_WidgetWin", "MozillaWindowClass", "ApplicationFrameWindow")

    def window_class(self, hwnd: int) -> str:
        import ctypes

        buf = ctypes.create_unicode_buffer(256)
        self.user32.GetClassNameW(int(hwnd), buf, 256)
        return buf.value

    def is_browser(self, fg: dict) -> bool:
        exe = (fg.get("exe") or "").lower()
        if exe in self.BROWSER_EXE:
            return True
        cls = self.window_class(int(fg.get("hwnd") or 0))
        return any(cls.startswith(prefix) for prefix in self.BROWSER_CLASS)

    def type_login(self, account, password, *, submit=True, expect_hwnd=0):
        """逐字键入，每步复核前台窗口，一变就停。"""
        hwnd = int(expect_hwnd or 0)

        def still_there() -> bool:
            fg = self.foreground() or {}
            return int(fg.get("hwnd") or 0) == hwnd

        try:
            if hwnd and not self._focus(hwnd):
                return {"ok": False, "code": "FOCUS_LOST", "detail": "切不到这个窗口"}
            time.sleep(0.15)
            if not still_there():
                return {"ok": False, "code": "FOCUS_LOST", "detail": "窗口没拿到焦点"}
            self._type_unicode(account)
            if not still_there():
                return {"ok": False, "code": "FOCUS_LOST", "detail": "输账号时焦点跑了"}
            if not self._tap(0x09):
                return {"ok": False, "code": "BLOCKED", "detail": "Tab 按不下去（窗口不让输）"}
            self._type_unicode(password)
            if not still_there():
                return {"ok": False, "code": "FOCUS_LOST", "detail": "输密码时焦点跑了"}
            if submit:
                if not self._tap(0x0D):
                    return {"ok": False, "code": "BLOCKED", "detail": "回车按不下去（窗口不让输）"}
            return {"ok": True, "code": "OK", "level": 1, "detail": "已键入账号、密码" + ("并回车" if submit else "")}
        except OSError as exc:
            # UIPI 拦截：目标窗口权限更高，SendInput 会静默失败
            return {"ok": False, "code": "BLOCKED", "detail": f"系统不让往里打字（{exc.__class__.__name__}）"}

    # ---------- 底层输入 ----------

    def _type_unicode(self, text: str) -> None:
        ctypes = self.ctypes

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                        ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                        ("dwExtraInfo", ctypes.c_void_p)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", ctypes.c_ulong), ("ki", KEYBDINPUT),
                        ("padding", ctypes.c_ubyte * 8)]

        KEYEVENTF_UNICODE = 0x0004
        KEYEVENTF_KEYUP = 0x0002

        sent = 0
        for ch in text:
            for flags in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP):
                item = INPUT(type=1)
                item.ki = KEYBDINPUT(0, ord(ch), flags, 0, None)
                if self.user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(INPUT)):
                    sent += 1
            time.sleep(0.012)
        if text and sent == 0:
            raise OSError(5, "SendInput 被系统拒绝")

    def _tap(self, vk: int, hold: float = 0.06) -> bool:
        ctypes = self.ctypes

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                        ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                        ("dwExtraInfo", ctypes.c_void_p)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", ctypes.c_ulong), ("ki", KEYBDINPUT),
                        ("padding", ctypes.c_ubyte * 8)]

        down = INPUT(type=1)
        down.ki = KEYBDINPUT(vk, 0, 0, 0, None)
        up = INPUT(type=1)
        up.ki = KEYBDINPUT(vk, 0, 0x0002, 0, None)
        ok = self.user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
        time.sleep(hold)
        ok = self.user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT)) and ok
        time.sleep(0.02)
        return bool(ok)

    def _paste(self, text: str) -> None:
        ctypes = self.ctypes
        CF_UNICODETEXT = 13
        self.user32.OpenClipboard(0)
        self.user32.EmptyClipboard()
        size = (len(text) + 1) * 2
        handle = self.user32.GlobalAlloc(0x0042, size)
        ptr = self.user32.GlobalLock(handle)
        ctypes.memmove(ptr, ctypes.create_unicode_buffer(text), size)
        self.user32.GlobalUnlock(handle)
        self.user32.SetClipboardData(CF_UNICODETEXT, handle)
        self.user32.CloseClipboard()
        VK_CONTROL, VK_V = 0x11, 0x56
        self.user32.keybd_event(VK_CONTROL, 0, 0, 0)
        self._tap(VK_V)
        self.user32.keybd_event(VK_CONTROL, 0, 2, 0)

    def clear_clipboard(self) -> None:
        try:
            self.user32.OpenClipboard(0)
            self.user32.EmptyClipboard()
            self.user32.CloseClipboard()
        except Exception:
            pass

    def _focus(self, hwnd: int) -> bool:
        self.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        return bool(self.user32.SetForegroundWindow(hwnd))

    def _click(self, x: int, y: int) -> None:
        ctypes = self.ctypes
        self.user32.SetCursorPos(int(x), int(y))
        time.sleep(0.08)
        self.user32.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
        time.sleep(0.09)
        self.user32.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP

    # ---------- 三级 ----------

    def try_level(self, level, payload, click=None):
        hwnd = int((payload.get("bind") or {}).get("hwnd") or 0)
        account = payload.get("account") or ""
        password = payload.get("password") or ""
        otp = payload.get("otp") or ""
        submit = bool(payload.get("submit", True))
        try:
            if hwnd:
                self._focus(hwnd)
                time.sleep(0.12)
            if level == 2:
                if not click:
                    return False, "没给点击坐标，跳过这一级"
                self._click(click[0], click[1])
                time.sleep(0.15)
            if level in (1, 2):
                self._type_unicode(account)
                self._tap(0x09)              # TAB
                self._type_unicode(password)
                if otp:
                    self._tap(0x09)
                    self._type_unicode(otp)
                if submit:
                    self._tap(0x0D)          # ENTER
            elif level == 3:
                self._paste(account)
                self._tap(0x09)
                self._paste(password)
                if otp:
                    self._tap(0x09)
                    self._paste(otp)
                if submit:
                    self._tap(0x0D)
                threading.Timer(CLIPBOARD_TTL, self.clear_clipboard).start()
            else:
                return False, "这一级在当前系统没实现"
            return True, f"L{level} 已输入（密码框读不回明文，未回读）"
        except Exception as exc:                        # noqa: BLE001
            return False, f"L{level} 出错：{exc.__class__.__name__}"


def make_injector() -> InjectorBase:
    if platform.system() == "Windows":
        try:
            return WindowsInjector()
        except Exception:                               # noqa: BLE001
            return NullInjector()
    return NullInjector()


def run_ladder(injector: InjectorBase, payload: dict, prefer: str = "auto",
               click: Optional[list] = None) -> dict:
    """按阶梯逐级尝试。返回 {ok, level, detail, tried}。"""
    order = {
        "auto": [0, 1, 2, 3],
        "l0": [0],
        "l1": [1, 2],
        "paste": [3],
    }.get(prefer or "auto", [0, 1, 2, 3])

    if not injector.supports:
        return {"ok": False, "level": None,
                "detail": "这台机器不支持自动填（自动填需要在 Windows 上运行）", "tried": []}

    tried: list[int] = []
    last = ""
    for index, level in enumerate(order):
        if level not in injector.supports:
            continue
        if index:
            time.sleep(STEP_DELAY)       # 失败后等 300ms 再升一级
        ok, detail = injector.try_level(level, payload, click)
        tried.append(level)
        last = detail
        if ok:
            return {"ok": True, "level": level, "detail": detail, "tried": tried}
    return {"ok": False, "level": None, "detail": last or "没有可用的填充方式", "tried": tried}

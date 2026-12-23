import io

def patch(path, pairs):
    s = io.open(path, encoding="utf-8").read()
    nl = "\r\n" if "\r\n" in s else "\n"
    for tag, old, new in pairs:
        o, n = old.replace("\n", nl), new.replace("\n", nl)
        if o in s:
            s = s.replace(o, n, 1)
            print("OK-" + tag)
        else:
            print("MISS-" + tag)
    io.open(path, "w", encoding="utf-8", newline="").write(s)

# ---------- 设置面板：第 4 个步进（锁定快捷键） ----------
patch(r"D:\PwmVault\repo\app\screen_settings.py", [
    ("panel", "PANEL = QRect(48, 360, 664, 790)", "PANEL = QRect(48, 360, 664, 880)"),
    ("row",
     """    ("autostart", "开机自启", "登录 Windows 后自动启动", [False, True], ""),""",
     """    ("autostart", "开机自启", "登录 Windows 后自动启动", [False, True], ""),
    ("hotkey", "锁定快捷键", "任何程序里按 Ctrl+Alt+P 回锁屏", [False, True], ""),"""),
    ("label",
     """        if key == "autostart":""",
     """        if key in ("autostart", "hotkey"):"""),
])

# ---------- shell.py：按键状态探测 ----------
patch(r"D:\PwmVault\repo\app\shell.py", [
    ("probe",
     '''# --------------------------------------------------------------------------
# 全局热键（占位）
# --------------------------------------------------------------------------''',
     '''# --------------------------------------------------------------------------
# 全局热键：Ctrl+Alt+P 回锁屏
#
# 不用 RegisterHotKey —— 那个会独占系统组合键，注册失败就没救；
# 改成每 120ms 探一次三个键的按键状态，代价可忽略，也不跟别的软件抢。
# --------------------------------------------------------------------------
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_P = 0x50


def hotkey_down() -> bool:
    """Ctrl + Alt + P 此刻是否都按着。"""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        return all(user32.GetAsyncKeyState(v) & 0x8000
                   for v in (VK_CONTROL, VK_MENU, VK_P))
    except Exception:
        return False


# --------------------------------------------------------------------------
# 全局热键（RegisterHotKey 版，留作参考/备用）
# --------------------------------------------------------------------------'''),
])

# -*- coding: utf-8 -*-
"""诊断：SetForegroundWindow 到底生没生效，并加 ALT 唤醒技巧。"""
import io

p = r"D:\PwmVault\repo\tests_ui\flow_menu.py"
s = io.open(p, encoding="utf-8").read()

old = '''def focus():
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    cur = ctypes.windll.kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(cur, tid, True)
    user32.SetForegroundWindow(hwnd)
    user32.AttachThreadInput(cur, tid, False)
'''

new = '''def focus(verbose=False):
    fg0 = user32.GetForegroundWindow()
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    cur = ctypes.windll.kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(cur, tid, True)
    user32.BringWindowToTop(hwnd)
    ok = user32.SetForegroundWindow(hwnd)
    # 前台锁兜底：先敲一下 ALT，系统会放行本进程设前台
    if user32.GetForegroundWindow() != hwnd:
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
        user32.SetFocus(hwnd)
    user32.AttachThreadInput(cur, tid, False)
    if verbose:
        print(f"fg: before={fg0} now={user32.GetForegroundWindow()} hwnd={hwnd} "
              f"setret={ok} same={user32.GetForegroundWindow() == hwnd}")
    return user32.GetForegroundWindow() == hwnd
'''

s = s.replace(old, new)
s = s.replace('click(380, 454, wait=0.6)', 'click(380, 454, wait=0.6)\nfocus(verbose=True)')

io.open(p, "w", encoding="utf-8", newline="\n").write(s)
print("patched")

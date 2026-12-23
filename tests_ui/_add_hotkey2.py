import io

p = r"D:\PwmVault\repo\app\main.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"

def rep(tag, old, new):
    global s
    o, n = old.replace("\n", nl), new.replace("\n", nl)
    if o in s:
        s = s.replace(o, n, 1)
        print("OK-" + tag)
    else:
        print("MISS-" + tag)

# 1) 字段 + 轮询定时器
rep("fields",
    """        self._last_touch_push = 0.0""",
    """        self._last_touch_push = 0.0
        self._hotkey_on = False
        self._hotkey_at = 0.0
        self._hotkey_timer = QTimer(self)
        self._hotkey_timer.setInterval(120)
        self._hotkey_timer.timeout.connect(self._poll_hotkey)""")

# 2) 轮询与开关
rep("methods",
    """    # ---- 显形：只在屏上亮几秒，不碰剪贴板 ----""",
    """    # ---- 锁定快捷键：Ctrl+Alt+P（任何程序里都管用） ----
    def apply_hotkey(self, on: bool) -> None:
        self._hotkey_on = bool(on)
        if self._hotkey_on:
            self._hotkey_timer.start()
        else:
            self._hotkey_timer.stop()

    def _poll_hotkey(self) -> None:
        if not self._hotkey_on:
            return
        import time as _t

        try:
            from shell import hotkey_down

            if not hotkey_down():
                return
        except Exception:
            return
        now = _t.time()
        if now - self._hotkey_at < 1.5:       # 按住不放手，别连环锁
            return
        self._hotkey_at = now
        if self._list is not None and self._list.isVisible():
            self.back_to_lock()
            if self._tray is not None:
                self._tray.notify("已锁定", "Ctrl+Alt+P，主密码回来")

    # ---- 显形：只在屏上亮几秒，不碰剪贴板 ----""")

# 3) 保存设置时应用
rep("save",
    """    def _save_settings(self, values: dict) -> None:""",
    """    def _save_settings(self, values: dict) -> None:
        if "hotkey" in values:
            self.apply_hotkey(values["hotkey"] is True)""")

io.open(p, "w", encoding="utf-8", newline="").write(s)
print("written")

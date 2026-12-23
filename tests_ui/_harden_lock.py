import io

p = r"D:\PwmVault\repo\app\main.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"


def rep(t, o, n):
    global s
    o, n = o.replace("\n", nl), n.replace("\n", nl)
    if o in s:
        s = s.replace(o, n, 1)
        print("OK-" + t)
    else:
        print("MISS-" + t)


rep("close",
    '''    def back_to_lock(self) -> None:
        if self._idle is not None:
            self._idle.stop()
        try:
            if self.vault is not None:
                self.vault.lock()
        except Exception:
            pass''',
    '''    def _close_all_panels(self) -> None:
        """锁屏/退出前把手上的面板都收起来，别留一层浮在锁屏上面。"""
        for attr in ("_settings", "_trash", "_io", "_edit", "_master", "_create"):
            w = getattr(self, attr, None)
            if w is None:
                continue
            try:
                w.hide()
            except Exception:
                pass

    def back_to_lock(self) -> None:
        if self._idle is not None:
            self._idle.stop()
        # 锁之前先把自己放进剪贴板的那份擦掉：锁了还留着密码没道理
        try:
            self._clear_clip()
        except Exception:
            pass
        self._close_all_panels()
        try:
            if self.vault is not None:
                self.vault.lock()
        except Exception:
            pass''')

# 锁屏时列表的显形/搜索状态也别留着
rep("reset_view",
    '''        if self._list is not None:
            self._list.hide()
        self._lock.show()''',
    '''        if self._list is not None:
            self._list.hide()
            try:
                self._list.hide_revealed()
                self._list.set_search("")
            except Exception:
                pass
        self._lock.show()''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

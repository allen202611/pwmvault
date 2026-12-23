import io

p = r"D:\PwmVault\repo\app\screen_list.py"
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

# 字段
rep("fields",
    """        self._backup_text = "—\"""",
    """        self._backup_text = "—"
        self._reveal_id = ""
        self._reveal_text = ""
        self._reveal_until = 0.0""")

# 定时器：接在 toast 定时器之后
rep("timer",
    """        self._toast_timer.setInterval(40)
        self._toast_timer.timeout.connect(self._tick_toast)""",
    """        self._toast_timer.setInterval(40)
        self._toast_timer.timeout.connect(self._tick_toast)

        self._reveal_timer = QTimer(self)
        self._reveal_timer.setInterval(400)
        self._reveal_timer.timeout.connect(self._tick_reveal)""")

# tick
rep("tick",
    """    def hide_revealed(self) -> None:""",
    """    def _tick_reveal(self) -> None:
        import time as _t

        if _t.time() >= self._reveal_until:
            self._reveal_timer.stop()
            self._reveal_id = ""
            self._reveal_text = ""
        self.update()

    def hide_revealed(self) -> None:""")

# start 定时器
rep("start",
    """        self._reveal_until = _t.time() + max(1, int(seconds))
        self.update()""",
    """        self._reveal_until = _t.time() + max(1, int(seconds))
        self._reveal_timer.start()
        self.update()""")

# 切换选中就收回去
rep("reconcile",
    """    def _reconcile_selection(self) -> None:""",
    """    def _reconcile_selection(self) -> None:
        self._reveal_id = ""
        self._reveal_text = ""
        self._reveal_until = 0.0""")

# set_entries 也清
rep("set_entries",
    """        self._sites = sites_from_entries(entries or [])
        self._empty = not self._sites""",
    """        self._sites = sites_from_entries(entries or [])
        self._empty = not self._sites
        self.hide_revealed()""")

io.open(p, "w", encoding="utf-8", newline="").write(s)
print("written")

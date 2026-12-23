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

patch(r"D:\PwmVault\repo\app\screen_lock.py", [
    ("init",
     """        self._error = ""
        self._door.setFocus()""",
     """        self._error = ""
        self._backup_text = "—"
        self._autolock_min = 0   # 0 = 还不知道（库没解开就读不到设置）
        self._door.setFocus()"""),

    ("meta",
     """    def show_ok(self) -> None:""",
     """    def set_meta(self, backup_text: str | None = None,
                 autolock_min: int | None = None) -> None:
        \"\"\"底部三条仪表吃真数据（锁屏态也能显示，不用解开库）。\"\"\"
        if backup_text is not None:
            self._backup_text = backup_text
        if autolock_min is not None:
            self._autolock_min = int(autolock_min)
        if not self._bar.state_unlocked:
            self.reset(repaint=False)
        self.update()

    def _gauge_items(self, unlocked: bool) -> list:
        auto = f"{self._autolock_min}:00" if self._autolock_min else "—"
        if unlocked:
            return [("库状态", "已解锁", C_GLOW),
                    ("上次备份", self._backup_text, C_TEXT_DIM),
                    ("自动锁定", auto, C_TEXT_DIM)]
        return [("库状态", "已锁", C_DANGER),
                ("上次备份", self._backup_text, C_TEXT_DIM),
                ("自动锁定", auto, C_TEXT_DIM)]

    def show_ok(self) -> None:"""),
])

patch(r"D:\PwmVault\repo\app\screen_lock.py", [
    ("showok",
     """        self._gauges.set_items([
            ("库状态", "已解锁", C_GLOW),
            ("上次备份", "—", C_TEXT_DIM),
            ("自动锁定", "5:00", C_TEXT_DIM),
        ])""",
     """        self._gauges.set_items(self._gauge_items(True))"""),

    ("reset",
     """    def reset(self) -> None:
        \"\"\"从列表屏退回来时回到干净锁定态。\"\"\"
        self._error = ""
        self._door.clear()
        self._bar.set_state(True, "已锁定", C_DANGER)
        self._gauges.set_items([
            ("库状态", "已锁", C_DANGER),
            ("上次备份", "—", C_TEXT_DIM),
            ("自动锁定", "—", C_TEXT_DIM),
        ])
        self._door.setFocus()
        self.update()""",
     """    def reset(self, repaint: bool = True) -> None:
        \"\"\"从列表屏退回来时回到干净锁定态。\"\"\"
        self._error = ""
        self._door.clear()
        self._bar.set_state(True, "已锁定", C_DANGER)
        self._gauges.set_items(self._gauge_items(False))
        if repaint:
            self._door.setFocus()
            self.update()"""),
])

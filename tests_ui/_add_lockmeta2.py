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

patch(r"D:\PwmVault\repo\app\main.py", [
    ("field",
     """        self.vault = vault
        self._fails = 0""",
     """        self.vault = vault
        self._fails = 0
        self._last_autolock = 5   # 锁屏态读不到库内设置，用上次已知值顶着"""),

    ("minutes",
     """    def _autolock_minutes(self) -> int:
        try:
            return int((self.vault.data.get("settings") or {}).get("autolockMinutes") or 5)
        except Exception:
            return 5""",
     """    def _autolock_minutes(self) -> int:
        try:
            m = int((self.vault.data.get("settings") or {}).get("autolockMinutes") or 5)
        except Exception:
            m = self._last_autolock
        self._last_autolock = m
        return m"""),

    ("age",
     """    def _refresh_meta(self) -> None:
        \"\"\"底部仪表的真数据：自动锁定分钟、上次备份距今。\"\"\"
        if self._list is None:
            return
        text = "—"
        try:
            folder = self.vault.backup_dir
            files = sorted(Path(folder).glob("vault-*.pvault"))
            if files:
                import time as _t

                age = _t.time() - files[-1].stat().st_mtime
                if age < 3600:
                    text = f"{max(1, int(age // 60))} 分钟前"
                elif age < 86400:
                    text = f"{int(age // 3600)} 小时前"
                else:
                    text = f"{int(age // 86400)} 天前"
        except Exception:
            text = "—"
        self._list.set_meta(autolock_min=self._autolock_minutes(), backup_text=text)""",
     """    def _backup_age_text(self) -> str:
        \"\"\"最近一次滚动备份距今，用文件 mtime 算，不解库。\"\"\"
        try:
            files = sorted(Path(self.vault.backup_dir).glob("vault-*.pvault"))
            if not files:
                return "—"
            import time as _t

            age = _t.time() - files[-1].stat().st_mtime
            if age < 60:
                return "刚刚"
            if age < 3600:
                return f"{max(1, int(age // 60))} 分钟前"
            if age < 86400:
                return f"{int(age // 3600)} 小时前"
            return f"{int(age // 86400)} 天前"
        except Exception:
            return "—"

    def _refresh_meta(self) -> None:
        \"\"\"底部仪表的真数据：自动锁定分钟、上次备份距今。\"\"\"
        if self._list is not None:
            self._list.set_meta(autolock_min=self._autolock_minutes(),
                                backup_text=self._backup_age_text())
        self._refresh_lock_meta()

    def _refresh_lock_meta(self) -> None:
        \"\"\"锁屏那三条仪表也吃真数据（未解锁也能读备份时间）。\"\"\"
        if self._lock is None:
            return
        try:
            self._lock.set_meta(backup_text=self._backup_age_text(),
                                autolock_min=self._last_autolock)
        except Exception:
            pass"""),

    ("unlock",
     """        # 解锁了才知道设置里开没开锁定快捷键
        try:
            self.apply_hotkey(bool((self.vault.data.get("settings") or {}).get("hotkey")))
        except Exception:
            pass
        self._lock.show_ok()""",
     """        # 解锁了才知道设置里开没开锁定快捷键
        try:
            self.apply_hotkey(bool((self.vault.data.get("settings") or {}).get("hotkey")))
        except Exception:
            pass
        self._refresh_lock_meta()
        self._lock.show_ok()"""),

    ("back",
     """        self._lock.show()
        self._lock.reset()""",
     """        self._lock.show()
        self._lock.reset()
        self._refresh_lock_meta()"""),
])

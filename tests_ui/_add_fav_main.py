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


rep("wire",
    '''            self._list.backup_now.connect(self._backup_now)''',
    '''            self._list.backup_now.connect(self._backup_now)
            self._list.toggle_fav.connect(self._toggle_fav)''')

rep("func",
    '''    def _backup_now(self) -> None:''',
    '''    def _toggle_fav(self, entry_id: str) -> None:
        """Ctrl+D：收藏夹一行，改完立刻存库并刷新列表（列表要重画那颗星）。"""
        try:
            ent = self.vault.get(entry_id) if self.vault is not None else None
        except Exception:
            ent = None
        if not ent:
            return
        now_fav = not bool(ent.get("fav"))
        ent = dict(ent)
        ent["fav"] = now_fav
        try:
            self.vault.upsert(ent)
            self.vault.save()
        except Exception:
            if self._list is not None:
                self._list.toast("没存上，稍后再试")
            return
        if self._list is not None:
            self._list.set_entries(self.vault.entries())
            self._list.toast("已收藏，列表上带 ★" if now_fav else "已取消收藏")

    def _backup_now(self) -> None:''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

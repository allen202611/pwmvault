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

# 接线
rep("connect",
    """            self._list.item_delete.connect(self._delete_entry)""",
    """            self._list.item_delete.connect(self._delete_entry)
            self._list.reveal_entry.connect(self._reveal_entry)""")

# 显示密码 + 外部变更检测
rep("methods",
    """    # ---- S1：回收站 ----""",
    """    # ---- 显形：只在屏上亮几秒，不碰剪贴板 ----
    def _reveal_entry(self, entry_id: str) -> None:
        if self.vault is None or not self.vault.unlocked:
            return
        ent = self.vault.get(entry_id)
        if not ent:
            if self._list is not None:
                self._list.toast("这条已经不在了")
            return
        secs = int((self.vault.data.get("settings") or {}).get("revealSeconds") or 8)
        if self._list is not None:
            self._list.show_revealed(entry_id, str(ent.get("password") or ""), secs)
            self.vault.audit("reveal", ent.get("title", ""), "ok")

    # ---- 库被外部改过：认出磁盘那份，认不出就提醒别覆盖 ----
    def _check_external(self) -> None:
        if self.vault is None or not self.vault.unlocked or self._list is None:
            return
        try:
            if not self.vault.external_change():
                return
            if self.vault.reload_disk():
                self._list.set_entries(self.vault.entries())
                self._refresh_meta()
                self._list.toast("库在外面被改过，已重新载入")
                self.vault.audit("reload", "disk", "ok")
            else:
                keep = self.vault.park_conflict()
                self._list.toast("磁盘上的库换了主密码或被覆盖，磁盘那份已另存副本")
                self.vault.audit("conflict", keep or "", "park")
        except Exception:
            pass

    # ---- S1：回收站 ----""")

# 轮询里带上（10s 一次，和自动锁定共用一个心跳）
rep("idle",
    """            if self.vault is not None and self.vault.should_autolock():""",
    """            self._check_external()
            if self.vault is not None and self.vault.should_autolock():""")

io.open(p, "w", encoding="utf-8", newline="").write(s)
print("written")

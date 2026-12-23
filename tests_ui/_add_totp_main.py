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
    '''            self._list.copy_account.connect(self._copy_account)''',
    '''            self._list.copy_account.connect(self._copy_account)
            self._list.copy_totp.connect(self._copy_totp)''')

rep("func",
    '''    def _clip_seconds(self) -> int:''',
    '''    def _copy_totp(self, entry_id: str) -> None:
        """复制两步验证码。码 30 秒就换，剪贴板按设置的秒数清。"""
        try:
            ent = self.vault.get(entry_id) if self.vault is not None else None
        except Exception:
            ent = None
        secret = str((ent or {}).get("totp") or "").strip()
        if not secret:
            if self._list is not None:
                self._list.toast("这条没记两步验证密钥")
            return
        try:
            from totp import now_code

            code, left = now_code(secret)
        except Exception:
            if self._list is not None:
                self._list.toast("这条的密钥读不出来，回去改一下")
            return
        QApplication.clipboard().setText(code)
        self._clip = code
        secs = self._clip_seconds()
        QTimer.singleShot(secs * 1000, self._clear_clip)
        try:
            self.vault.mark_used(entry_id)
            self.vault.audit("copy", (ent or {}).get("title", ""), "totp")
            self.vault.save()
        except Exception:
            pass
        if self._list is not None:
            self._list.toast(f"验证码已复制：{code}（还剩 {left} 秒）")

    def _clip_seconds(self) -> int:''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

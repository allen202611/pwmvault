import io

p = r"D:\PwmVault\repo\app\screen_list.py"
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


rep("signal",
    '''    copy_totp = Signal(str)    # 点验证码 → 复制六位码（传 entry id）''',
    '''    copy_totp = Signal(str)    # 点验证码 → 复制六位码（传 entry id）
    backup_now = Signal()      # Ctrl+B → 立刻存一次并留备份''')

rep("key",
    '''        elif key == Qt.Key.Key_N and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._tool(2)                       # Ctrl+N 新建''',
    '''        elif key == Qt.Key.Key_N and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._tool(2)                       # Ctrl+N 新建
        elif key == Qt.Key.Key_B and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.backup_now.emit()              # Ctrl+B 立刻备份''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

# main：接上
p = r"D:\PwmVault\repo\app\main.py"
s = io.open(p, encoding="utf-8").read()


def rep2(t, o, n):
    global s
    o, n = o.replace("\n", nl), n.replace("\n", nl)
    if o in s:
        s = s.replace(o, n, 1)
        print("OK-" + t)
    else:
        print("MISS-" + t)


rep2("wire",
     '''            self._list.copy_totp.connect(self._copy_totp)''',
     '''            self._list.copy_totp.connect(self._copy_totp)
            self._list.backup_now.connect(self._backup_now)''')

rep2("func",
     '''    def _clip_seconds(self) -> int:''',
     '''    def _backup_now(self) -> None:
        """Ctrl+B：马上存一次（save 会先滚动备份旧版本），再报个时间。"""
        if self.vault is None or not self.vault.unlocked:
            return
        try:
            self.vault.save()
            self._refresh_meta()
            n = len(sorted(Path(self.vault.backup_dir).glob("vault-*.pvault")))
        except Exception:
            if self._list is not None:
                self._list.toast("备份没成，看看磁盘空间")
            return
        if self._list is not None:
            self._list.toast(f"已备份（共 {n} 份历史）")

    def _clip_seconds(self) -> int:''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

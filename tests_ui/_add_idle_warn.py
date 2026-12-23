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


# 1) 记住"已经提醒过这一轮"
rep("init",
    '''        self._clip = ""''',
    '''        self._clip = ""
        self._idle_warned = False     # 这一轮空转是否已经报过「快锁了」''')

# 2) 动一下就重置提醒，下一轮还能提醒
rep("reset",
    '''                try:
                    self.vault.touch()
                except Exception:
                    pass''',
    '''                try:
                    self.vault.touch()
                    self._idle_warned = False
                except Exception:
                    pass''')

# 3) 锁之前先打个招呼：剩不到一分钟就提示，免得太突然
rep("warn",
    '''    def _check_idle(self) -> None:
        try:
            self._check_external()
            if self.vault is not None and self.vault.should_autolock():''',
    '''    def _check_idle(self) -> None:
        try:
            self._check_external()
            if self.vault is not None and self.vault.unlocked:
                left = int(self._autolock_minutes()) * 60 - int(self.vault.idle_seconds())
                if 0 < left <= 60:
                    if not self._idle_warned and self._list is not None:
                        self._idle_warned = True
                        self._list.toast(f"还有 {left} 秒自动锁定，动一下就不锁")
                elif left > 60:
                    self._idle_warned = False
            if self.vault is not None and self.vault.should_autolock():''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

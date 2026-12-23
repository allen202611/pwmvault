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


# 1) item 里带上 totp 密钥
rep("data",
    '''            "updated": (e.get("updatedAt") or "")[:10],
            "id": e.get("id"),''',
    '''            "updated": (e.get("updatedAt") or "")[:10],
            "id": e.get("id"),
            "totp": (e.get("totp") or "").strip(),''')

# 2) 命中区 + 信号
rep("hit_const",
    '''USER_HIT = QRect(DETAIL.left() + 104, DETAIL.top() + 70, 300, 28)   # 账号读数：点一下复制''',
    '''USER_HIT = QRect(DETAIL.left() + 104, DETAIL.top() + 70, 300, 28)   # 账号读数：点一下复制
TOTP_HIT = QRect(DETAIL.right() - 226, DETAIL.top() + 28, 210, 32)   # 验证码：点一下复制''')

rep("signal",
    '''    copy_account = Signal(str)  # 点账号读数 / Ctrl+Shift+C → 复制账号（传 entry id）''',
    '''    copy_account = Signal(str)  # 点账号读数 / Ctrl+Shift+C → 复制账号（传 entry id）
    copy_totp = Signal(str)    # 点验证码 → 复制六位码（传 entry id）''')

# 3) 命中分支
rep("hit",
    '''        if REVEAL_HIT.contains(pos) and self._selected()[1] is not None:
            return ("reveal",)''',
    '''        if REVEAL_HIT.contains(pos) and self._selected()[1] is not None:
            return ("reveal",)
        _it = self._selected()[1]
        if TOTP_HIT.contains(pos) and _it and _it.get("totp"):
            return ("copy_totp",)''')

# 4) 点下去
rep("act",
    '''        elif key[0] == "copy_user":
            self._copy_account()''',
    '''        elif key[0] == "copy_user":
            self._copy_account()
        elif key[0] == "copy_totp":
            site, item = self._selected()
            if item and item.get("id"):
                self.copy_totp.emit(item["id"])''')

# 5) 选中变了就换计时器
rep("sync_call1",
    '''        elif key[0] == "item":
            self._sel_key = key
            self.update()''',
    '''        elif key[0] == "item":
            self._sel_key = key
            self._sync_totp_timer()
            self.update()''')

rep("sync_call2",
    '''            self._sites[key[1]]["expanded"] = not self._sites[key[1]]["expanded"]
            self._reconcile_selection()
            self.update()''',
    '''            self._sites[key[1]]["expanded"] = not self._sites[key[1]]["expanded"]
            self._reconcile_selection()
            self._sync_totp_timer()
            self.update()''')

# 6) 计时器本体：只有选中的条目真带密钥才每秒刷
rep("timer",
    '''    def _copy_account(self) -> None:''',
    '''    def _sync_totp_timer(self) -> None:
        """选中的条目带密钥才每秒重绘一次（验证码会自己跳）。"""
        site, item = self._selected()
        want = bool(item and item.get("totp"))
        if want and not self._totp_timer.isActive():
            self._totp_timer.start(1000)
        elif not want and self._totp_timer.isActive():
            self._totp_timer.stop()

    def _copy_account(self) -> None:''')

rep("timer_init",
    '''        self._hover = None''',
    '''        self._hover = None
        self._totp_timer = QTimer(self)
        self._totp_timer.setInterval(1000)
        self._totp_timer.timeout.connect(self._tick_totp)''')

rep("timer_tick",
    '''    def _sync_totp_timer(self) -> None:''',
    '''    def _tick_totp(self) -> None:
        site, item = self._selected()
        if not (item and item.get("totp")):
            self._totp_timer.stop()
            return
        self.update(TOTP_HIT.adjusted(-8, -8, 8, 8))

    def _sync_totp_timer(self) -> None:''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

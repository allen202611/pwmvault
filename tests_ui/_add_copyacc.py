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

patch(r"D:\PwmVault\repo\app\screen_list.py", [
    ("const",
     """REVEAL_HIT = QRect(DETAIL.left() + 154, DETAIL.top() + 100, 250, 30)""",
     """REVEAL_HIT = QRect(DETAIL.left() + 154, DETAIL.top() + 100, 250, 30)
USER_HIT = QRect(DETAIL.left() + 104, DETAIL.top() + 70, 300, 28)   # 账号读数：点一下复制"""),

    ("signal",
     """    reveal_entry = Signal(str)  # 点密码读数 → 临时显示明文（传 entry id）""",
     """    reveal_entry = Signal(str)  # 点密码读数 → 临时显示明文（传 entry id）
    copy_account = Signal(str)  # 点账号读数 / Ctrl+Shift+C → 复制账号（传 entry id）"""),

    ("hit",
     """        if REVEAL_HIT.contains(pos) and self._selected()[1] is not None:
            return ("reveal",)""",
     """        if USER_HIT.contains(pos) and self._selected()[1] is not None:
            return ("copy_user",)
        if REVEAL_HIT.contains(pos) and self._selected()[1] is not None:
            return ("reveal",)"""),

    ("activate",
     """        elif key[0] == "reveal":
            eid = self._entry_id(self._sel_key)
            if eid:
                self.reveal_entry.emit(eid)""",
     """        elif key[0] == "reveal":
            eid = self._entry_id(self._sel_key)
            if eid:
                self.reveal_entry.emit(eid)
        elif key[0] == "copy_user":
            self._copy_account()"""),

    ("method",
     """    def _move_sel(self, step: int) -> None:""",
     """    def _copy_account(self) -> None:
        site, item = self._selected()
        if site is None:
            self.toast("先选一条再复制")
            return
        if item is None:
            if not site["items"]:
                self.toast("这个站点里没有条目")
                return
            item = site["items"][0]
        if not item.get("id"):
            self.toast("这是演示数据，没有真实账号")
            return
        if not (item.get("user") or "").strip():
            self.toast("这条没记账号")
            return
        self.copy_account.emit(item["id"])

    def _move_sel(self, step: int) -> None:"""),

    ("keys",
     """        elif key == Qt.Key.Key_C and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._tool(1)                       # Ctrl+C 复制""",
     """        elif (key == Qt.Key.Key_C
              and e.modifiers() & Qt.KeyboardModifier.ControlModifier
              and e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self._copy_account()                # Ctrl+Shift+C 复制账号
        elif key == Qt.Key.Key_F and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._search_focus = True           # Ctrl+F 直接进搜索
            self._caret.start()
            self.update()
        elif key == Qt.Key.Key_C and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._tool(1)                       # Ctrl+C 复制"""),

    ("paint_hint",
     """        _caps(p, lx, y1, "USERNAME", size=9, spacing=1)
        p.setFont(font_num(13))
        p.setPen(C_TEXT)
        p.drawText(vx, y1, item["user"] if item else site["domain"])""",
     """        _caps(p, lx, y1, "USERNAME", size=9, spacing=1)
        p.setFont(font_num(13))
        p.setPen(C_TEXT)
        user_text = item["user"] if item else site["domain"]
        p.drawText(vx, y1, user_text)
        if item:
            uw = QFontMetrics(font_num(13)).horizontalAdvance(user_text)
            p.setFont(font_num(11))
            p.setPen(C_TEXT_OFF)
            p.drawText(vx + uw + 8, y1, "点一下复制")"""),
])

patch(r"D:\PwmVault\repo\app\main.py", [
    ("connect",
     """        self._list.new_item.connect(self.open_new_entry)""",
     """        self._list.copy_account.connect(self._copy_account)
        self._list.new_item.connect(self.open_new_entry)"""),

    ("method",
     """    def _clip_seconds(self) -> int:""",
     """    def _copy_account(self, entry_id: str) -> None:
        \"\"\"复制账号。和密码一样限时清剪贴板、一样算"用过"。\"\"\"
        try:
            ent = self.vault.get(entry_id) if self.vault is not None else None
        except Exception:
            ent = None
        user = str((ent or {}).get("account") or "")
        if not user.strip():
            if self._list is not None:
                self._list.toast("这条没记账号")
            return
        QApplication.clipboard().setText(user)
        self._clip = user
        secs = self._clip_seconds()
        QTimer.singleShot(secs * 1000, self._clear_clip)
        try:
            self.vault.mark_used(entry_id)
            self.vault.audit("copy", (ent or {}).get("title", ""), "account")
            self.vault.save()
        except Exception:
            pass
        if self._list is not None:
            self._list.toast(f"账号已复制：{user}（{secs} 秒后清剪贴板）")

    def _clip_seconds(self) -> int:"""),
])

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


rep("data",
    '''            "totp": (e.get("totp") or "").strip(),''',
    '''            "totp": (e.get("totp") or "").strip(),
            "fav": bool(e.get("fav")),''')

rep("signal",
    '''    backup_now = Signal()      # Ctrl+B → 立刻存一次并留备份''',
    '''    backup_now = Signal()      # Ctrl+B → 立刻存一次并留备份
    toggle_fav = Signal(str)   # Ctrl+D → 收藏/取消收藏（传 entry id）''')

rep("key",
    '''        elif key == Qt.Key.Key_B and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.backup_now.emit()              # Ctrl+B 立刻备份''',
    '''        elif key == Qt.Key.Key_B and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.backup_now.emit()              # Ctrl+B 立刻备份
        elif key == Qt.Key.Key_D and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            _site, _item = self._selected()     # Ctrl+D 收藏 / 取消
            if _item is not None and _item.get("id"):
                self.toggle_fav.emit(_item["id"])''')

rep("star",
    '''        # 带两步验证的条目点串前挂一枚 2FA 小牌：一眼知道这条能取码
        if item.get("totp"):
            _dw = QFontMetrics(font_num(13)).horizontalAdvance(dots)
            br = QRect(r.right() - 20 - _dw - 8 - 34, r.center().y() - 9, 34, 18)''',
    '''        # 带两步验证的条目点串前挂一枚 2FA 小牌：一眼知道这条能取码
        _dw = QFontMetrics(font_num(13)).horizontalAdvance(dots)
        _cursor = r.right() - 20 - _dw - 8
        if item.get("fav"):
            _cursor -= 20
            p.setFont(font_ui(12, 700))
            p.setPen(QColor("#D9A441"))
            p.drawText(QRect(_cursor, r.top(), 16, r.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "★")
        if item.get("totp"):
            br = QRect(_cursor - 34, r.center().y() - 9, 34, 18)''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

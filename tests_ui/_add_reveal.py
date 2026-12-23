import io

p = r"D:\PwmVault\repo\app\screen_list.py"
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

# 1) 信号
rep("signal",
    """    item_delete = Signal(str)  # 删除某条目（Delete）""",
    """    item_delete = Signal(str)  # 删除某条目（Delete）
    reveal_entry = Signal(str)  # 点密码读数 → 临时显示明文（传 entry id）""")

# 2) 密码区点击矩形（模块级，放在 COPY_BTN 定义后）
rep("rect",
    """NEW_BTN = QRect(W // 2 - 116, 772, 232, 56)""",
    """NEW_BTN = QRect(W // 2 - 116, 772, 232, 56)

# 详情卡 PASSWORD 读数那块（点一下临时显形）
REVEAL_HIT = QRect(DETAIL.left() + 154, DETAIL.top() + 100, 250, 30)""")

# 3) _hit
rep("hit",
    """        if COPY_BTN.contains(pos):
            return ("tool", 1)""",
    """        if REVEAL_HIT.contains(pos) and self._selected()[1] is not None:
            return ("reveal",)
        if COPY_BTN.contains(pos):
            return ("tool", 1)""")

# 4) _activate
rep("activate",
    """        elif key[0] == "tool":
            self._tool(key[1])""",
    """        elif key[0] == "tool":
            self._tool(key[1])
        elif key[0] == "reveal":
            eid = self._entry_id(self._sel_key)
            if eid:
                self.reveal_entry.emit(eid)""")

# 5) 状态字段 + 方法
rep("state",
    """    def set_search(self, text: str) -> None:""",
    """    def show_revealed(self, entry_id: str, text: str, seconds: int = 8) -> None:
        \"\"\"临时显示明文：到点自己收回去，不留状态。\"\"\"
        import time as _t

        self._reveal_id = entry_id
        self._reveal_text = text or ""
        self._reveal_until = _t.time() + max(1, int(seconds))
        self.update()

    def hide_revealed(self) -> None:
        self._reveal_id = ""
        self._reveal_text = ""
        self._reveal_until = 0.0
        self.update()

    def _revealed_now(self) -> bool:
        import time as _t

        return bool(self._reveal_text) and _t.time() < self._reveal_until

    def set_search(self, text: str) -> None:""")

rep("fields",
    """        self._last_touch_push = 0.0""",
    """        self._last_touch_push = 0.0""") if False else None

# 6) 绘制：PASSWORD 行支持明文
rep("paint",
    """            p.setPen(C_TEXT)
            dots = "•" * min(item["len"], 16)
            p.drawText(vx, y2, dots)
            dw = QFontMetrics(font_num(13)).horizontalAdvance(dots)
            p.setFont(font_num(11))
            p.setPen(C_TEXT_OFF)
            p.drawText(vx + dw + 10, y2, f"{item['len']} 位")""",
    """            eid = self._entry_id(self._sel_key)
            if self._revealed_now() and eid == self._reveal_id:
                p.setPen(C_GLOW)
                p.drawText(vx, y2, self._reveal_text)
                dw = QFontMetrics(font_num(13)).horizontalAdvance(self._reveal_text)
                import time as _t

                p.setFont(font_num(11))
                p.setPen(C_TEXT_OFF)
                p.drawText(vx + dw + 10, y2,
                           f"{max(1, int(self._reveal_until - _t.time()))} 秒后隐藏")
            else:
                p.setPen(C_TEXT)
                dots = "•" * min(item["len"], 16)
                p.drawText(vx, y2, dots)
                dw = QFontMetrics(font_num(13)).horizontalAdvance(dots)
                p.setFont(font_num(11))
                p.setPen(C_TEXT_OFF)
                p.drawText(vx + dw + 10, y2, f"{item['len']} 位 · 点一下显形")""")

io.open(p, "w", encoding="utf-8", newline="").write(s)
print("written")

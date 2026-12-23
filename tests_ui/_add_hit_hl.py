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


# 命中高亮工具（画在模块级，两个行绘制都用）
rep("helper",
    '''def sites_from_entries(entries: list[dict]) -> list[dict]:''',
    '''def _draw_hit(p: QPainter, x: int, y: int, text: str, q: str, pen) -> None:
    """把搜索命中的那一段用安全绿标出来，其余照旧。q 已小写。"""
    if not q or not text:
        p.setPen(pen)
        p.drawText(x, y, text)
        return
    i = text.lower().find(q)
    if i < 0:
        p.setPen(pen)
        p.drawText(x, y, text)
        return
    fm = QFontMetrics(p.font())
    pre, hit, post = text[:i], text[i:i + len(q)], text[i + len(q):]
    p.setPen(pen)
    p.drawText(x, y, pre)
    x2 = x + fm.horizontalAdvance(pre)
    p.setPen(C_GLOW)
    p.drawText(x2, y, hit)
    x3 = x2 + fm.horizontalAdvance(hit)
    p.setPen(pen)
    p.drawText(x3, y, post)


def sites_from_entries(entries: list[dict]) -> list[dict]:''')

rep("site",
    '''        p.setPen(C_TEXT if selected else _shift(QColor("#DEE1E5"), dark))
        p.drawText(x, r.top() + 27, site["name"])''',
    '''        _draw_hit(p, x, r.top() + 27, site["name"], self._query.strip().lower(),
                  C_TEXT if selected else _shift(QColor("#DEE1E5"), dark))''')

rep("label",
    '''        p.setFont(font_ui(17, 600))
        p.setPen(C_TEXT if selected else _shift(QColor("#DDE1E6"), dark))
        p.drawText(x, r.top() + 27, item["label"])''',
    '''        p.setFont(font_ui(17, 600))
        _q = self._query.strip().lower()
        _draw_hit(p, x, r.top() + 27, item["label"], _q,
                  C_TEXT if selected else _shift(QColor("#DDE1E6"), dark))''')

rep("user",
    '''        p.setFont(font_num(14))
        p.setPen(QColor("#A8AEB6") if selected else C_TEXT_DIM)
        p.drawText(x, r.top() + 46, item["user"])''',
    '''        p.setFont(font_num(14))
        _draw_hit(p, x, r.top() + 46, item["user"], _q,
                  QColor("#A8AEB6") if selected else C_TEXT_DIM)''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

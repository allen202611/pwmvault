# -*- coding: utf-8 -*-
"""修三处：行上到期牌太宽被裁 / 详情卡右上"到期 已过期"重复 / PASSWORD 后缀压到 UPDATED。"""
import io

# ---- expiry：行上要的是短牌
p = r"D:\PwmVault\repo\app\expiry.py"
s = io.open(p, encoding="utf-8").read()
s = s.replace('''def label(days: int | None, *, long: bool = False) -> tuple[str, str]:
    """(文案, 级别)。级别给上色用：none / ok / soon / expired。"""
    if days is None:
        return ("", "none")
    if days < 0:
        return (f"已过期 {-days} 天", "expired")
    if days == 0:
        return ("今天到期", "soon")
    if long:
        return (f"还剩 {days} 天", "soon" if days <= SOON_DAYS else "ok")
    return (f"{days} 天", "soon" if days <= SOON_DAYS else "ok")''',
'''def label(days: int | None, *, long: bool = False, short: bool = False) -> tuple[str, str]:
    """(文案, 级别)。级别给上色用：none / ok / soon / expired。

    short 是给列表行那枚小牌用的：那格只有 50 多像素，
    写"已过期 13 天"会被裁掉尾字，所以行上只说"已过期"。
    """
    if days is None:
        return ("", "none")
    if days < 0:
        return ("已过期" if short else f"已过期 {-days} 天", "expired")
    if days == 0:
        return ("今天到期", "soon")
    if long:
        return (f"还剩 {days} 天", "soon" if days <= SOON_DAYS else "ok")
    if short:
        return (f"{days} 天", "soon" if days <= SOON_DAYS else "ok")
    return (f"{days} 天后到期", "soon" if days <= SOON_DAYS else "ok")''')
io.open(p, "w", encoding="utf-8", newline="\n").write(s)
print("expiry ok")

# ---- 列表屏：牌宽 58 + short 文案；详情卡右上不再重复"到期"；PASSWORD 后缀避让
p = r"D:\PwmVault\repo\app\screen_list.py"
s = io.open(p, encoding="utf-8").read()

s = s.replace('''        if _exp_urgent(_exp):
            _txt, _lvl = _exp_label(_exp)
            _ec = C_DANGER if _lvl == "expired" else C_WARN
            _br = QRect(_cursor - 52, r.center().y() - 10, 52, 20)''',
'''        if _exp_urgent(_exp):
            _txt, _lvl = _exp_label(_exp, short=True)
            _ec = C_DANGER if _lvl == "expired" else C_WARN
            _br = QRect(_cursor - 58, r.center().y() - 10, 58, 20)''')
s = s.replace('''            _cursor -= 58
        if item.get("fav"):''', '''            _cursor -= 64
        if item.get("fav"):''')

s = s.replace('''            _et, _elv = _exp_label(_sel_exp, long=True)
            _ec = C_DANGER if _elv == "expired" else C_WARN
            p.setFont(font_ui(12, 700))
            p.setPen(_ec)
            p.drawText(QRect(D.left(), top + 8, D.width() - 32, 18),
                       Qt.AlignmentFlag.AlignRight, f"到期 {_et}")''',
'''            _et, _elv = _exp_label(_sel_exp, long=True)
            _ec = C_DANGER if _elv == "expired" else C_WARN
            p.setFont(font_ui(12, 700))
            p.setPen(_ec)
            p.drawText(QRect(D.left(), top + 8, D.width() - 32, 18),
                       Qt.AlignmentFlag.AlignRight, _et)''')

# PASSWORD 行的说明后缀：算一下还剩多少宽度，放不下就只说"点一下"
s = s.replace('''                p.setFont(font_num(11))
                p.setPen(C_TEXT_OFF)
                p.drawText(vx + dw + 10, y2,
                           f"{max(1, int(self._reveal_until - _t.time()))} 秒后隐藏")''',
'''                p.setFont(font_num(11))
                p.setPen(C_TEXT_OFF)
                _suffix = f"{max(1, int(self._reveal_until - _t.time()))} 秒后隐藏"
                if QFontMetrics(font_num(11)).horizontalAdvance(_suffix) > rx - 8 - (vx + dw + 10):
                    _suffix = ""
                if _suffix:
                    p.drawText(vx + dw + 10, y2, _suffix)''')

s = s.replace('''                p.setFont(font_num(11))
                p.setPen(C_TEXT_OFF)
                p.drawText(vx + dw + 10, y2, f"{item['len']} 位 · 点一下显形")''',
'''                p.setFont(font_num(11))
                p.setPen(C_TEXT_OFF)
                _suffix = f"{item['len']} 位 · 点一下显形"
                _avail = rx - 8 - (vx + dw + 10)
                if QFontMetrics(font_num(11)).horizontalAdvance(_suffix) > _avail:
                    _suffix = "点一下显形"
                if QFontMetrics(font_num(11)).horizontalAdvance(_suffix) > _avail:
                    _suffix = ""
                if _suffix:
                    p.drawText(vx + dw + 10, y2, _suffix)''')

io.open(p, "w", encoding="utf-8", newline="\n").write(s)
print("screen_list ok")

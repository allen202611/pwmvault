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


rep("row",
    '''        p.setFont(font_num(13))
        p.setPen(QColor("#8A9199"))
        p.drawText(QRect(r.left(), r.top(), r.width() - 20, r.height()),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   "•" * min(item["len"], 14))''',
    '''        dots = "•" * min(item["len"], 14)
        p.setFont(font_num(13))
        p.setPen(QColor("#8A9199"))
        p.drawText(QRect(r.left(), r.top(), r.width() - 20, r.height()),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, dots)
        # 带两步验证的条目点串前挂一枚 2FA 小牌：一眼知道这条能取码
        if item.get("totp"):
            _dw = QFontMetrics(font_num(13)).horizontalAdvance(dots)
            br = QRect(r.right() - 20 - _dw - 8 - 34, r.center().y() - 9, 34, 18)
            p.fillRect(br, QColor(18, 38, 30))
            p.setPen(QPen(QColor(77, 255, 166, 100), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(br)
            p.setFont(font_num(10, 700))
            p.setPen(C_GLOW)
            p.drawText(br, Qt.AlignmentFlag.AlignCenter, "2FA")''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

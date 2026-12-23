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


rep("paint_block",
    '''            if _code:
                _txt = spaced(_code)
                _fm = QFontMetrics(font_num(20, 700))
                _w = _fm.horizontalAdvance(_txt)
                p.setFont(font_num(20, 700))
                p.setPen(C_WARN if _left <= 5 else C_GLOW)
                p.drawText(TOTP_HIT, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                           _txt)
                p.setFont(font_num(11))
                p.setPen(C_TEXT_OFF)
                p.drawText(QRect(TOTP_HIT.left(), TOTP_HIT.top(),
                                 TOTP_HIT.width() - _w - 10, TOTP_HIT.height()),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                           f"{_left}s")
                _caps(p, TOTP_HIT.left(), TOTP_HIT.bottom() + 12, "VERIFY · 点一下复制",
                      size=9, spacing=1)''',
    '''            if _code:
                _txt = spaced(_code)
                _fm = QFontMetrics(font_num(20, 700))
                _w = _fm.horizontalAdvance(_txt)
                _hot = _left <= 5
                p.setFont(font_num(20, 700))
                p.setPen(C_WARN if _hot else C_GLOW)
                p.drawText(TOTP_HIT, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                           _txt)
                p.setFont(font_num(11))
                p.setPen(C_TEXT_OFF)
                p.drawText(QRect(TOTP_HIT.left(), TOTP_HIT.top(),
                                 TOTP_HIT.width() - _w - 10, TOTP_HIT.height()),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                           f"{_left}s")
                # 码下面一条 30 秒走完的进度线：一眼知道还剩多少，比写小字干净
                _bx = TOTP_HIT.right() - _w
                _bw = max(2, int(_w * _left / 30.0))
                p.fillRect(QRect(_bx, TOTP_HIT.bottom() - 6, _w, 2), QColor("#22262C"))
                p.fillRect(QRect(_bx, TOTP_HIT.bottom() - 6, _bw, 2),
                           C_WARN if _hot else C_GLOW)''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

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


rep("init",
    '''        self._hover_key = None
        self._scroll = 0.0''',
    '''        self._hover_key = None
        self._totp_timer = QTimer(self)
        self._totp_timer.setInterval(1000)
        self._totp_timer.timeout.connect(self._tick_totp)
        self._scroll = 0.0''')

# 详情卡右上角画验证码
rep("paint",
    '''        # 两列仪器读数：左列账号密码，右列强度与时间（右列贴面板右缘）''',
    '''        # 右上角：条目的两步验证码（点一下复制；剩 5 秒内转琥珀，提醒手快点）
        if item and item.get("totp"):
            try:
                from totp import now_code, spaced

                _code, _left = now_code(item["totp"])
            except Exception:
                _code, _left = "", 0
            if _code:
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
                      size=9, spacing=1)

        # 两列仪器读数：左列账号密码，右列强度与时间（右列贴面板右缘）''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

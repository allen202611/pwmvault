import io

p = r"D:\PwmVault\repo\app\screen_edit.py"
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


rep("sub",
    '''        p.setFont(font_ui(13))
        p.setPen(C_TEXT_OFF)
        p.drawText(PANEL.left() + PAD, PANEL.top() + 74,
                   "改完点保存，本机上立刻生效" if self._editing
                   else "存进本机加密库，不联网、不上传")''',
    '''        # 副标题位置兼做错误行：垂直空间就这么多，不另开地盘
        p.setFont(font_ui(13, 700 if self._err else 400))
        p.setPen(C_GLOW_RED if self._err else C_TEXT_OFF)
        p.drawText(PANEL.left() + PAD, PANEL.top() + 74,
                   self._err or ("改完点保存，本机上立刻生效" if self._editing
                                 else "存进本机加密库，不联网、不上传"))''')

rep("rm_errbox",
    '''        if self._err:
            p.setFont(font_ui(13, 700))
            p.setPen(C_GLOW_RED)
            p.drawText(QRect(PANEL.left() + PAD, sep - 34, PANEL.width() - PAD * 2, 26),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       self._err)
''', "")

io.open(p, "w", encoding="utf-8", newline="").write(s)

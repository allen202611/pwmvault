import io

p = r"D:\PwmVault\repo\app\screen_edit.py"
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


# 1) 初始化错误文字
rep("err_init",
    """        self._gen_len = 20          # 设置里「生成密码长度」会覆盖""",
    """        self._gen_len = 20          # 设置里「生成密码长度」会覆盖
        self._err = ""              # 校验不过时在按钮上方说的话""")

# 2) reset 清掉
rep("err_reset",
    """        self._editing = None
        self._armed = 0.0""",
    """        self._editing = None
        self._armed = 0.0
        self._err = \"\"""")

# 3) 提交时写文字而不只是 toast_hint
rep("err_submit",
    """                self.toast_hint = "两步验证密钥不对：应是 base32（如 JBSWY3DPEHPK3PXP）或 otpauth:// 链接\"""",
    """                self._err = "两步验证密钥不对：应是 base32（如 JBSWY3DPEHPK3PXP）或 otpauth:// 链接\"""")

rep("err_title",
    """        if not self._edits["title"].text().strip():
            self._edits["title"].setFocus()
            self._flash = 1.0
            self.update()
            return""",
    """        if not self._edits["title"].text().strip():
            self._edits["title"].setFocus()
            self._flash = 1.0
            self._err = "站点 / 名称不能空着"
            self.update()
            return""")

# 4) 绘制：红框跟着出错的那个字段；错误文字画在分隔线上面；分隔线跟按钮走
rep("paint_flash",
    """            if key == "title" and getattr(self, "_flash", 0) > 0:""",
    """            if key in ("title", "totp") and getattr(self, "_flash", 0) > 0:""")

rep("paint_sep",
    """        # 分隔线
        sep = PANEL.top() + 526
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(PANEL.left() + PAD, sep, PANEL.right() - PAD, sep)""",
    """        # 分隔线（跟着按钮走，别写死偏移 —— 字段数一变就会错位）
        sep = self.CANCEL_BTN.top() - 20
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(PANEL.left() + PAD, sep, PANEL.right() - PAD, sep)
        if self._err:
            p.setFont(font_ui(13, 700))
            p.setPen(C_GLOW_RED)
            p.drawText(QRect(PANEL.left() + PAD, sep - 30, PANEL.width() - PAD * 2, 24),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       self._err)""")

# 5) 正常提交后清掉错误
rep("err_clear",
    """        self.submitted.emit(self._build_entry())""",
    """        self._err = \"\"
        self.submitted.emit(self._build_entry())""")

# 6) 点击输入框时清掉红框闪一下
rep("err_click",
    """        if key == Qt.Key.Key_Escape:""",
    """        if key == Qt.Key.Key_Escape:""")

io.open(p, "w", encoding="utf-8", newline="").write(s)

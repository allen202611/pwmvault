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


rep("init_bad",
    '''        self._err = ""              # 校验不过时在按钮上方说的话''',
    '''        self._err = ""              # 校验不过时说的话（画在副标题位置）
        self._bad = ""              # 哪个字段出了错，只给它描红''')

rep("reset_bad",
    '''        self._err = ""''',
    '''        self._err = ""
        self._bad = ""''')

rep("title_bad",
    '''            self._err = "站点 / 名称不能空着"''',
    '''            self._err = "站点 / 名称不能空着"
            self._bad = "title"''')

rep("totp_bad",
    '''                self._err = "两步验证密钥不对：应是 base32（如 JBSWY3DPEHPK3PXP）或 otpauth:// 链接"''',
    '''                self._err = "密钥不对：应填 base32（如 JBSWY3DPEHPK3PXP）"
                self._bad = "totp"''')

rep("paint_bad",
    '''            if key in ("title", "totp") and getattr(self, "_flash", 0) > 0:''',
    '''            if key == self._bad and getattr(self, "_flash", 0) > 0:''')

rep("sub_font",
    '''        p.setFont(font_ui(13, 700 if self._err else 400))''',
    '''        p.setFont(font_ui(12, 700 if self._err else 400))''')

rep("clear_bad",
    '''        self._err = ""
        self.submitted.emit(self._build_entry())''',
    '''        self._err = ""
        self._bad = ""
        self.submitted.emit(self._build_entry())''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

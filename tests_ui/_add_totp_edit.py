import io

def patch(path, pairs):
    s = io.open(path, encoding="utf-8").read()
    nl = "\r\n" if "\r\n" in s else "\n"
    for tag, old, new in pairs:
        o, n = old.replace("\n", nl), new.replace("\n", nl)
        if o in s:
            s = s.replace(o, n, 1)
            print("OK-" + tag)
        else:
            print("MISS-" + tag)
    io.open(path, "w", encoding="utf-8", newline="").write(s)

patch(r"D:\PwmVault\repo\app\screen_edit.py", [
    ("panel",
     """PANEL = QRect(48, 300, 664, 700)""",
     """PANEL = QRect(48, 258, 664, 784)      # 6 个字段，比原来高一行"""),

    ("fields",
     """    ("password", "密码", "留空也行，点「生成」", False),
    ("notes", "备注", "放一句提醒，别放密码", False),""",
     """    ("password", "密码", "留空也行，点「生成」", False),
    ("totp", "两步验证密钥", "可选：base32 密钥，或 otpauth:// 链接", False),
    ("notes", "备注", "放一句提醒，别放密码", False),"""),

    ("set",
     """        for key in ("title", "url", "account", "password", "notes"):""",
     """        for key in ("title", "url", "account", "password", "totp", "notes"):"""),

    ("build",
     """            "notes": v["notes"],
            "updatedAt": now,
        })""",
     """            "notes": v["notes"],
            "totp": totp_norm,
            "updatedAt": now,
        })"""),

    ("build_norm",
     """        entry = dict(self._editing or {})
        entry.update({""",
     """        try:
            from totp import is_valid_secret, parse_secret
        except Exception:
            is_valid_secret, parse_secret = (lambda _r: True), (lambda r: (r or "").strip())
        raw_totp = v["totp"].strip()
        totp_norm = parse_secret(raw_totp) if raw_totp else ""
        if raw_totp and not is_valid_secret(raw_totp):
            totp_norm = raw_totp      # 校验在 _submit 里拦，这里只做规范化

        entry = dict(self._editing or {})
        entry.update({"""),

    ("submit",
     """    def _submit(self) -> None:
        if not self._edits["title"].text().strip():
            self._edits["title"].setFocus()
            self._flash = 1.0
            self.update()
            return
        self.submitted.emit(self._build_entry())""",
     """    def _submit(self) -> None:
        if not self._edits["title"].text().strip():
            self._edits["title"].setFocus()
            self._flash = 1.0
            self.update()
            return
        raw_totp = self._edits["totp"].text().strip()
        if raw_totp:
            try:
                from totp import is_valid_secret
            except Exception:
                is_valid_secret = lambda _r: True     # noqa: E731
            if not is_valid_secret(raw_totp):
                self._edits["totp"].setFocus()
                self._flash = 1.0
                self.toast_hint = "两步验证密钥不对：应是 base32（如 JBSWY3DPEHPK3PXP）或 otpauth:// 链接"
                self.update()
                return
        self.submitted.emit(self._build_entry())"""),
])

# 逐字段输入框：secret 只给密码
p = r"D:\PwmVault\repo\app\screen_edit.py"
print("skip-mono")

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

patch(r"D:\PwmVault\repo\app\screen_settings.py", [
    ("panel",
     """PANEL = QRect(48, 360, 664, 880)""",
     """PANEL = QRect(48, 290, 664, 970)"""),

    ("rows",
     """    ("clipboardSeconds", "剪贴板清除", "复制密码后自动清空", [10, 15, 30, 60, 120], "秒"),""",
     """    ("clipboardSeconds", "剪贴板清除", "复制密码后自动清空", [10, 15, 30, 60, 120], "秒"),
    ("genLength", "生成密码长度", "编辑页点「生成」时给几位", [12, 16, 20, 24, 32], "位"),"""),
])

patch(r"D:\PwmVault\repo\app\screen_edit.py", [
    ("len_state",
     """    def _gen_password(self, n: int = 20) -> None:
        while True:""",
     """    def set_gen_len(self, n: int) -> None:
        \"\"\"设置里定的默认长度（12/16/20/24/32）。\"\"\"
        try:
            n = int(n)
        except Exception:
            n = 20
        self._gen_len = n if n in (12, 16, 20, 24, 32) else 20

    def _gen_password(self, n: int | None = None) -> None:
        n = int(n or getattr(self, "_gen_len", 20))
        while True:"""),
])

# 编辑面板 __init__ 里初始化 _gen_len
p = r"D:\PwmVault\repo\app\screen_edit.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"
anchor = "        self._flash = 0.0" + nl
if anchor in s and "_gen_len" not in s.split("def set_gen_len")[0]:
    s = s.replace(anchor, anchor + "        self._gen_len = 20" + nl, 1)
    print("OK-init")
else:
    print("SKIP-init")
io.open(p, "w", encoding="utf-8", newline="").write(s)

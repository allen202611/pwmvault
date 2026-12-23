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


rep("import_re",
    '''import secrets
import string''',
    '''import re
import secrets
import string''')

rep("strength",
    '''SIZE_POOL = string.ascii_letters + string.digits + "!#%&*+-=?@^_"''',
    '''SIZE_POOL = string.ascii_letters + string.digits + "!#%&*+-=?@^_"

_STRENGTH_TEXT = {1: "太弱", 2: "一般", 3: "较强", 4: "很强"}


def strength_of(password: str) -> int:
    """和列表屏同一套口径：长度 + 字符种类。那边只显示，这里边打边算。"""
    n = len(password or "")
    kinds = sum(1 for pat in ("[a-z]", "[A-Z]", "[0-9]", "[^A-Za-z0-9]")
                if re.search(pat, password or ""))
    score = 0
    if n >= 8:
        score += 1
    if n >= 12:
        score += 1
    if n >= 16:
        score += 1
    if kinds >= 3:
        score += 1
    return max(1, min(4, score))''')

rep("live",
    '''            ed.returnPressed.connect(self._submit)''',
    '''            ed.returnPressed.connect(self._submit)
            if key == "password":
                ed.textChanged.connect(lambda *_: self.update())''')

rep("paint",
    '''            p.setFont(font_ui(12, 600))
            p.setPen(C_TEXT_DIM if not req else C_TEXT)
            p.drawText(PANEL.left() + PAD, y + 8,
                       label + ("　必填" if req else ""))''',
    '''            p.setFont(font_ui(12, 600))
            p.setPen(C_TEXT_DIM if not req else C_TEXT)
            p.drawText(PANEL.left() + PAD, y + 8,
                       label + ("　必填" if req else ""))

            # 密码这一行：边打边给强度，别等存进库里才在列表看到「太弱」
            if key == "password":
                pwd = self._edits["password"].text()
                if pwd:
                    lv = strength_of(pwd)
                    seg_x = PANEL.right() - PAD - 122
                    for i in range(4):
                        seg = QRect(seg_x + i * 13, y - 1, 10, 8)
                        p.fillRect(seg, C_GLOW if i < lv else QColor("#22262C"))
                    p.setFont(font_ui(12, 700))
                    p.setPen(C_GLOW if lv >= 3 else QColor("#C9A227"))
                    p.drawText(QRect(PANEL.right() - PAD - 76, y - 10, 76, 20),
                               Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                               _STRENGTH_TEXT[lv])''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

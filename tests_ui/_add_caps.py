import io

# 1) shell.py：查大写锁定
p = r"D:\PwmVault\repo\app\shell.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"
add = '''

def caps_locked() -> bool:
    """大写锁定开着没有。输主密码时最容易吃这个亏，锁屏上得提醒一句。"""
    try:
        import ctypes

        return bool(ctypes.windll.user32.GetKeyState(0x14) & 1)
    except Exception:
        return False
'''
if "def caps_locked" not in s:
    s = s.rstrip() + add.replace("\n", nl)
    print("OK-shell")
else:
    print("SKIP-shell")
io.open(p, "w", encoding="utf-8", newline="").write(s)

# 2) screen_lock.py：轮询 + 红色提示
p = r"D:\PwmVault\repo\app\screen_lock.py"
s = io.open(p, encoding="utf-8").read()


def rep(t, o, n):
    global s
    o, n = o.replace("\n", nl), n.replace("\n", nl)
    if o in s:
        s = s.replace(o, n, 1)
        print("OK-" + t)
    else:
        print("MISS-" + t)


rep("import",
    '''        self._error = ""
        self._backup_text = "—"''',
    '''        self._error = ""
        self._caps = False
        self._caps_timer = QTimer(self)
        self._caps_timer.setInterval(500)
        self._caps_timer.timeout.connect(self._tick_caps)
        self._caps_timer.start()
        self._backup_text = "—"''')

rep("tick",
    '''    def _on_submit(self, pwd: str) -> None:''',
    '''    def _tick_caps(self) -> None:
        try:
            from shell import caps_locked

            on = bool(caps_locked())
        except Exception:
            on = False
        if on != self._caps:
            self._caps = on
            self.update()

    def _on_submit(self, pwd: str) -> None:''')

rep("paint",
    '''        # 键盘提示
        p.setFont(font_ui(15, 500))
        p.setPen(C_TEXT_OFF)
        p.drawText(0, 882, 760, 22, Qt.AlignmentFlag.AlignHCenter,
                   "Ctrl+V 粘贴 · Esc 清空 · 连续错 3 次停手")''',
    '''        # 大写锁定开着：先喊一声，免得输对了却被换成大写
        if self._caps:
            p.setFont(font_ui(16, 700))
            p.setPen(C_GLOW_RED)
            p.drawText(0, 852, 760, 22, Qt.AlignmentFlag.AlignHCenter,
                       "⚠ 大写锁定开着 · 密码会被输成大写")

        # 键盘提示
        p.setFont(font_ui(15, 500))
        p.setPen(C_TEXT_OFF)
        p.drawText(0, 882, 760, 22, Qt.AlignmentFlag.AlignHCenter,
                   "Ctrl+V 粘贴 · Esc 清空 · 连续错 3 次停手")''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

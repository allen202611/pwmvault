"""找回与提示：忘记主密码的两条退路。

- 密码提示：解锁前就显示在锁屏上，所以只能明文存 ui.json。
  保存前会拿它去试一次主密码校验：提示等于主密码（含去掉空格）直接拒绝。
- 救援码：24 位随机码，把库的密钥再包一层存进信封；
  主密码忘了，用它把库打开。救援码明文存在库内 payload 里
  （库解开就能再抄一次），随库一起加密、随库一起同步。

救援码的「发到邮箱」是打开系统默认邮件客户端（mailto:），
正文里带码，由用户自己点发送——程序本身不联网、不碰邮箱服务器。

对外：
    panel = RecoverPanel(parent)
    panel.set_vault(vault)
    panel.hint_saved.connect(fn)        # 存提示
    panel.recovery_changed.connect(fn)  # 生成/关闭救援码后刷新
    panel.cancelled.connect(fn)
"""

from __future__ import annotations

import os
from urllib.parse import quote

from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFileDialog, QLineEdit, QWidget

from ui_theme import (
    C_DANGER,
    C_EDGE_LO,
    C_GLOW,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    C_WARN,
    font_num,
    font_ui,
    paint_btn,
    paint_inset,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

W, H = 760, 1340
PANEL = QRect(48, 300, 664, 640)
PAD = 28
HINT_SLOT = QRect(76, 424, 470, 52)
MAIL_SLOT = QRect(76, 760, 430, 52)


def copy_text(text: str) -> None:
    try:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(text)
    except Exception:
        pass


def _now_text() -> str:
    try:
        from datetime import datetime

        return datetime.now().strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def _edit(parent: QWidget, placeholder: str) -> QLineEdit:
    e = QLineEdit(parent)
    e.setPlaceholderText(placeholder)
    e.setStyleSheet(
        "QLineEdit{background:transparent;border:none;color:#E6E8EB;"
        "selection-background-color:#2E7D5B;selection-color:#F2FFF8;"
        "padding:0 12px;}"
    )
    e.setFont(font_ui(17, 600))
    return e


class RecoverPanel(QWidget):
    hint_saved = Signal(str)
    recovery_changed = Signal()
    cancelled = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._vault = None
        self._hover = None
        self._msg = ""
        self._msg_bad = False
        self._fresh = ""       # 刚生成的码，整段大字显示一次

        self._hint = _edit(self, "一句话，只有你自己看得懂（例：老家门牌+大学）")
        self._hint.setGeometry(HINT_SLOT.adjusted(12, 6, -12, -6))

        self._mail = _edit(self, "你的邮箱，例：me@example.com")
        self._mail.setGeometry(MAIL_SLOT.adjusted(12, 6, -12, -6))

        self.CLOSE_BTN = QRect(PANEL.right() - PAD - 96, PANEL.top() + 22, 96, 44)
        self.SAVE_HINT = QRect(PANEL.right() - PAD - 120, HINT_SLOT.top() + 6, 120, 40)
        self.GEN_BTN = QRect(PANEL.left() + PAD, 644, 236, 52)
        self.COPY_BTN = QRect(PANEL.right() - PAD - 314, 644, 150, 52)
        self.OFF_BTN = QRect(self.COPY_BTN.right() + 14, 644, 150, 52)
        self.MAIL_BTN = QRect(PANEL.right() - PAD - 150, MAIL_SLOT.top() + 6, 150, 40)
        self.FILE_BTN = QRect(PANEL.left() + PAD, 848, 236, 46)
        self._btn = BtnLayer()

    def _register(self) -> None:
        on = self._recovery_on()
        self._btn.clear()
        self._btn.add("close", self.CLOSE_BTN)
        self._btn.add("save_hint", self.SAVE_HINT)
        self._btn.add("gen", self.GEN_BTN, enabled=not on)
        self._btn.add("copy", self.COPY_BTN, enabled=on)
        self._btn.add("off", self.OFF_BTN, enabled=on)
        self._btn.add("mail", self.MAIL_BTN, enabled=on)
        self._btn.add("file", self.FILE_BTN, enabled=on)

    # ------------------------------------------------------------ 数据
    def set_vault(self, vault) -> None:
        self._vault = vault
        self._fresh = ""
        self._msg = ""
        try:
            import i18n

            self._hint.setText(str(i18n.get_pref("hint", "") or ""))
            self._mail.setText(str(i18n.get_pref("recovery_email", "") or ""))
        except Exception:
            self._hint.setText("")
            self._mail.setText("")
        self.update()

    @property
    def has_recovery(self) -> bool:
        try:
            return bool(self._vault and self._vault.has_recovery)
        except Exception:
            return False

    def _recovery_on(self) -> bool:
        return self.has_recovery or bool(self._fresh)

    def _code(self) -> str:
        try:
            return (self._vault.recovery_code() if self._vault else "") or self._fresh
        except Exception:
            return self._fresh

    def _masked(self) -> str:
        code = ""
        try:
            code = self._vault.recovery_code() if self._vault else ""
        except Exception:
            code = ""
        if not code:
            return "已设置 · 想看完整码请点「复制」"
        first = code.split("-")[0]
        return f"{first}-****-****-****-****-****"

    # ------------------------------------------------------------ 提示校验
    def _hits_password(self, text: str) -> bool:
        """提示是不是就是主密码。只试两种写法：argon2 一次几百毫秒，别多试。"""
        if not self._vault:
            return False
        for c in (text.strip(), text.strip().replace(" ", "")):
            if not c:
                continue
            try:
                if self._vault.verify_master(c):
                    return True
            except Exception:
                pass
        return False

    # ------------------------------------------------------------ 交互
    def _hits(self, p):
        if self.CLOSE_BTN.contains(p):
            return "close"
        if self.SAVE_HINT.contains(p):
            return "save_hint"
        if self._recovery_on():
            if self.COPY_BTN.contains(p):
                return "copy"
            if self.OFF_BTN.contains(p):
                return "off"
            if self.MAIL_BTN.contains(p):
                return "mail"
            if self.FILE_BTN.contains(p):
                return "file"
        elif self.GEN_BTN.contains(p):
            return "gen"
        return None

    def mousePressEvent(self, e) -> None:
        p = e.position().toPoint()
        self._register()
        # 唯一闸门：禁用的键（救援码未开启时的复制/关闭/邮件/文件）在这里被吃掉
        key = self._btn.press(p)
        if key == "close":
            self.cancelled.emit()
            return
        if key == "save_hint":
            self._save_hint()
            return
        if key == "gen":
            self._gen()
            return
        if key == "copy":
            code = self._code()
            if not code:
                self._say("读不到救援码，可先「换一个」", bad=True)
                return
            copy_text(code)
            self._fresh = self._fresh or code
            self._say("救援码已复制 · 15 分钟后剪贴板自动清空", bad=False)
            QTimer.singleShot(900000, lambda: copy_text(""))
            return
        if key == "off":
            try:
                self._vault.disable_recovery()
            except Exception as exc:
                self._say(f"关闭失败：{exc}", bad=True)
                return
            self._fresh = ""
            self.recovery_changed.emit()
            self._say("救援码已关闭", bad=False)
            return
        if key == "mail":
            self._mail_code()
            return
        if key == "file":
            self._save_file()
            return
        if not PANEL.contains(p):
            self.cancelled.emit()

    def _save_hint(self) -> None:
        text = self._hint.text().strip()
        if text and len(text) < 2:
            self._say("提示太短，至少两个字，等于给贼递线索", bad=True)
            return
        if text and self._hits_password(text):
            self._say("提示不能和主密码一样（也不能只差空格）· 请换一句", bad=True)
            self._hint.setFocus()
            self._hint.selectAll()
            return
        self.hint_saved.emit(text)
        self._say("提示已保存到锁屏", bad=False)

    def _gen(self) -> None:
        try:
            self._fresh = self._vault.enable_recovery()
        except Exception as exc:
            self._say(f"生成失败：{exc}", bad=True)
            return
        self.recovery_changed.emit()
        self._say("新救援码已生成 · 发邮箱或抄下来", bad=False)

    def _mail_body(self, code: str) -> str:
        return (
            "密码保险柜 · 救援码（请长期保存，别和库文件放在一起）\n\n"
            f"救援码：{code}\n\n"
            "用途：主密码忘了时，在锁屏点「忘记主密码？用救援码解锁」，粘贴这串码即可打开库。\n"
            "注意：拿到这串码的人可以打开你的库；主密码本身不会因此改变。\n"
            f"生成时间：{_now_text()}\n"
        )

    def _mail_code(self) -> None:
        code = self._code()
        if not code:
            self._say("还没有救援码，先点「生成救援码」", bad=True)
            return
        addr = self._mail.text().strip()
        try:
            import i18n

            i18n.set_pref("recovery_email", addr)
        except Exception:
            pass
        url = (f"mailto:{quote(addr)}"
               f"?subject={quote('密码保险柜 救援码')}"
               f"&body={quote(self._mail_body(code))}")
        try:
            os.startfile(url)      # 交给系统默认邮件客户端，程序自己不联网
        except Exception:
            self._say("没有可用的邮件客户端，改用「存成文件」", bad=True)
            return
        try:
            self._vault.audit("recovery", "vault", "mail")
        except Exception:
            pass
        self._say("已交给邮件客户端 · 请在那边点发送（程序自己不联网）", bad=False)

    def _save_file(self) -> None:
        code = self._code()
        if not code:
            self._say("还没有救援码，先点「生成救援码」", bad=True)
            return
        default = os.path.join(os.path.expanduser("~"), "Desktop",
                               "密码保险柜-救援码.txt")
        try:
            path, _ = QFileDialog.getSaveFileName(self, "保存救援码", default,
                                                  "文本文件 (*.txt)")
        except Exception:
            path = ""
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self._mail_body(code))
        except Exception as exc:
            self._say(f"写文件失败：{exc}", bad=True)
            return
        self._say("已保存 · 建议再拷到 U 盘或另一台设备", bad=False)

    def _say(self, msg: str, bad: bool) -> None:
        self._msg = msg
        self._msg_bad = bad
        self.update()

    def mouseMoveEvent(self, e) -> None:
        p = e.position().toPoint()
        self._register()
        self._btn.hot(p)
        hit = self._hits(p)
        if hit != self._hover:
            self._hover = hit
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()

    # ------------------------------------------------------------ 绘制
    def paintEvent(self, e) -> None:
        self._register()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)
        paint_panel(p, PANEL, radius=3, base_hex="#1A1D22")

        p.setFont(font_ui(23, 700))
        p.setPen(C_TEXT)
        p.drawText(QRect(PANEL.left() + PAD, PANEL.top() + 34,
                         PANEL.width() - PAD * 2 - 112, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "找回与提示")
        p.setFont(font_ui(15, 400))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(PANEL.left() + PAD, PANEL.top() + 66,
                         PANEL.width() - PAD * 2, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "主密码忘了的两条退路 · 都在本机，不联网")
        # 页头下双线：上 #33383F 1px，下 #070909 1px
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(PANEL.left() + PAD, PANEL.top() + 96,
                   PANEL.right() - PAD, PANEL.top() + 96)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawLine(PANEL.left() + PAD, PANEL.top() + 97,
                   PANEL.right() - PAD, PANEL.top() + 97)
        paint_btn(p, self.CLOSE_BTN, "关闭", state=self._btn.state("close"),
                  font=font_ui(15, 700), radius=2)

        # ---- 一、密码提示 ----
        p.setFont(font_ui(17, 700))
        p.setPen(C_TEXT)
        p.drawText(PANEL.left() + PAD, HINT_SLOT.top() - 16, "密码提示")
        paint_inset(p, HINT_SLOT, depth=3, radius=2)
        paint_btn(p, self.SAVE_HINT, "保存提示", state=self._btn.state("save_hint"),
                  font=font_ui(14, 700), radius=2)
        p.setFont(font_ui(12))
        p.setPen(C_WARN)
        p.drawText(PANEL.left() + PAD, HINT_SLOT.bottom() + 22,
                   "明文保存（解锁前要显示）· 和主密码相同会被拒绝，提示本身不进库")

        # ---- 二、救援码 ----
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(PANEL.left() + PAD, 520, PANEL.right() - PAD, 520)

        p.setFont(font_ui(17, 700))
        p.setPen(C_TEXT)
        p.drawText(PANEL.left() + PAD, 550, "救援码")
        p.setFont(font_ui(12))
        p.setPen(C_TEXT_OFF)
        p.drawText(PANEL.left() + PAD, 572,
                   "忘了主密码时用它把库打开；主密码不变")

        if self._recovery_on():
            code = self._fresh or self._masked()
            p.setFont(font_num(19 if self._fresh else 16, 700))
            p.setPen(C_GLOW if self._fresh else C_TEXT_DIM)
            p.drawText(QRect(PANEL.left() + PAD, 588, PANEL.width() - PAD * 2, 30),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, code)
            p.setFont(font_ui(12))
            p.setPen(C_TEXT_OFF)
            p.drawText(PANEL.left() + PAD, 630,
                       "只显示这一次 · 请立刻发邮箱或抄写，库里另存一份可再复制"
                       if self._fresh else
                       "已设置 · 锁屏上会出现「忘记主密码？」的入口")
            paint_btn(p, self.COPY_BTN, "复制救援码", state=self._btn.state("copy"),
                      font=font_ui(14, 700), radius=2)
            paint_btn(p, self.OFF_BTN, "关闭救援码", state=self._btn.state("off"),
                      text_color=C_WARN, font=font_ui(14, 700), radius=2)
        else:
            p.setFont(font_ui(13))
            p.setPen(C_TEXT_OFF)
            p.drawText(QRect(PANEL.left() + PAD, 588, PANEL.width() - PAD * 2, 40),
                       Qt.AlignmentFlag.AlignLeft,
                       "没设救援码：主密码一忘，库就打不开了（我们也看不到你的密码）")
            paint_btn(p, self.GEN_BTN, "生成救援码", state=self._btn.state("gen"),
                      font=font_ui(15, 700), radius=2)

        # ---- 三、发到邮箱 / 存成文件 ----
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(PANEL.left() + PAD, 716, PANEL.right() - PAD, 716)

        p.setFont(font_ui(17, 700))
        p.setPen(C_TEXT)
        p.drawText(PANEL.left() + PAD, 746, "发到邮箱")
        paint_inset(p, MAIL_SLOT, depth=3, radius=2)
        paint_btn(p, self.MAIL_BTN, "发到邮箱", state=self._btn.state("mail"),
                  font=font_ui(14, 700), radius=2)
        p.setFont(font_ui(12))
        p.setPen(C_TEXT_OFF)
        p.drawText(PANEL.left() + PAD, MAIL_SLOT.bottom() + 18,
                   "打开系统邮件客户端，正文已带码，由你自己点发送 · 程序不联网")
        paint_btn(p, self.FILE_BTN, "存成文件", state=self._btn.state("file"),
                  font=font_ui(14, 700), radius=2)
        p.setFont(font_ui(12))
        p.setPen(C_TEXT_OFF)
        p.drawText(self.FILE_BTN.right() + 16, 872,
                   "没装邮件客户端就存文件，再拷到 U 盘或另一台机器")

        if self._msg:
            p.setFont(font_ui(14, 700))
            p.setPen(C_DANGER if self._msg_bad else C_GLOW)
            p.drawText(QRect(PANEL.left() + PAD, PANEL.bottom() - 30,
                             PANEL.width() - PAD * 2, 26),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       self._msg)

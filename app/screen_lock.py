"""锁屏：竖屏 760×1340。

构图：一整块门板包住全部交互件和仪表，像一台设备的正面。
状态条 / 标题 / 门板（盘 + 铭牌 + 解锁 + 元信息 + 仪表）/ 版本
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QTimer, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFontMetrics, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QWidget

from version import DISPLAY as VERSION_TEXT

from ui_theme import (
    C_DANGER,
    C_DEEP,
    C_EDGE_HI,
    C_GLOW,
    C_GLOW_RED,
    C_OK,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    C_WARN,
    font_num,
    font_ui,
    paint_btn,
    paint_door,
    paint_glow_dot,
    paint_inset,
    paint_noise,
    paint_vignette,
)
from ui_widgets import BtnLayer, GaugeStrip, InsetButton, StatusBar, VaultDoor

DOOR = QRect(24, 140, 712, 1130)          # 140..1270
PLAQUE = QRect(200, 724, 360, 56)        # 状态灯板：灯 + 状态字，高 56
RECOVERY_LINK = QRect(76, 1008, 608, 26)    # 门板空白处，设了救援码才显示
SETTINGS_RECT = QRect(600, 56, 120, 32)      # 右上「设置」：解锁前能改语言
NEW_VAULT_LINK = QRect(76, 1042, 608, 30)   # 再建一个库（给另一个人用），热区高 32
NEW_VAULT_ALONE = QRect(76, 1008, 608, 32)  # 没设救援码时它自己居中一行

# 快捷解锁入口行：解锁键与操作提示之间那条空档，最多 4 个小自绘芯片
QUICK_ROW_Y = 870
QUICK_CHIP_H = 30
QUICK_CHIP_W = 169
QUICK_GAP = 12
QUICK_LEFT = 24
QUICK_LABELS = {"hello": "Hello", "nfc": "NFC", "phone": "手机", "voice": "语音"}


class _Noise(QWidget):
    """全窗口噪点覆盖层：鼠标穿透，永远压在子控件之上。"""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        paint_noise(p, self.rect(), alpha=30)


class LockScreen(QWidget):
    unlocked = Signal(str)   # 带主密码
    recovery = Signal(str)   # 带救援码
    new_vault = Signal()     # 点「新建一个保险柜」
    prefs = Signal()         # 点右上角「设置」（解锁前也要能改语言）
    quick_unlock = Signal(str)  # 点快捷解锁入口，带通道名
    phone_code = Signal(str)    # 手机验证器：门板里输的 6 位码

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(760, 1340)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._hint = ""
        self._recovery_ok = False
        self._vault_count = 1
        self._mode = "master"
        self._quick: list[dict] = []
        self._quick_idx = -1
        self._quick_hover = None
        self._new_vault_hover = False
        self._btn = BtnLayer()          # 按钮四态与点击闸门（0.7.20）
        self._btn.add("prefs", SETTINGS_RECT)

        self._bar = StatusBar(self)
        self._bar.setGeometry(0, 0, 760, 48)
        self._bar.set_state(True, "已锁定", C_DANGER)

        self._door = VaultDoor(self, diameter=480)
        self._door.setGeometry(140, 220, 480, 480)
        self._door.submitted.connect(self._on_submit)
        self._door.changed.connect(self._sync_unlock_btn)

        self._unlock_btn = InsetButton("解 锁", self, width=360, height=56, accent=True)
        self._unlock_btn.setGeometry(200, 788, 360, 56)
        self._unlock_btn.setEnabled(False)   # 主密码为空时禁用；输进字来再点亮
        self._unlock_btn.clicked.connect(lambda: self._on_submit(self._door.text))

        self._gauges = GaugeStrip(self)
        self._gauges.setGeometry(56, 1072, 648, 90)

        self._error = ""
        self._caps = False
        self._caps_timer = QTimer(self)
        self._caps_timer.setInterval(500)
        self._caps_timer.timeout.connect(self._tick_caps)
        self._caps_timer.start()
        self._backup_text = "—"
        self._autolock_min = 0   # 0 = 还不知道（库没解开就读不到设置）
        self._door.setFocus()

    # ---- 交互 ----
    def _sync_unlock_btn(self) -> None:
        """输入一变立刻同步解锁键态；_tick_caps 里那次是兜底。"""
        self._unlock_btn.setEnabled(bool(self._door.text))

    def _tick_caps(self) -> None:
        try:
            from shell import caps_locked

            on = bool(caps_locked())
        except Exception:
            on = False
        if on != self._caps:
            self._caps = on
        # 解锁键跟着输入框走：有字才点亮，空了就禁用（禁用态点不下去）
        self._unlock_btn.setEnabled(bool(self._door.text))
        self.update()

    def _on_submit(self, pwd: str) -> None:
        if not pwd:
            self._unlock_btn.setEnabled(False)
            self._set_error("请输入主密码")
            return
        self._unlock_btn.setEnabled(True)
        if self._mode == "phone":
            self.phone_code.emit(pwd)
            return
        if self._mode == "recovery":
            self.recovery.emit(pwd)
            return
        self.unlocked.emit(pwd)

    def ask_phone(self) -> None:
        """切到「手机验证码」输入态：门板当输入框用，不另弹窗口。"""
        self._mode = "phone"
        self._error = ""
        self._door.caption = "P H O N E   C O D E"
        self._door.placeholder = "输入手机上的 6 位验证码"
        self._door.clear()
        self._door.setFocus()
        self.update()

    # ---- 救援码 / 密码提示 ----
    def set_hint(self, text: str) -> None:
        self._hint = str(text or "")
        self.update()

    def set_recovery_available(self, ok: bool) -> None:
        self._recovery_ok = bool(ok)
        if not ok and self._mode == "recovery":
            self._mode = "master"
        self.update()

    def _new_vault_rect(self) -> QRect:        return NEW_VAULT_LINK if self._recovery_ok else NEW_VAULT_ALONE

    def set_vault_count(self, n: int) -> None:
        self._vault_count = max(1, int(n or 1))
        self.update()

    def set_quick_channels(self, states: dict) -> None:
        """喂各通道状态；只有「已开启且可用」的才渲染入口。

        states: {channel: {"enabled": bool, "available": bool, "reason": str, ...}}
        """
        self._quick = []
        self._quick_idx = -1
        chips = [(ch, QUICK_LABELS.get(ch, ch))
                 for ch in ("hello", "nfc", "phone", "voice")
                 if ((states or {}).get(ch) or {}).get("enabled")
                 and ((states or {}).get(ch) or {}).get("available")]
        # 整行居中：1~4 个芯片都落在页面中线上，不靠左堆
        n = len(chips)
        if n:
            span = DOOR.width() - 32
            w = min(QUICK_CHIP_W, (span - (n - 1) * QUICK_GAP) // n)
            total = n * w + (n - 1) * QUICK_GAP
            x0 = max(DOOR.left() + 16, (self.width() - total) // 2)
            for i, (ch, label) in enumerate(chips):
                x = x0 + i * (w + QUICK_GAP)
                rect = QRect(x, QUICK_ROW_Y, w, QUICK_CHIP_H)
                self._quick.append({
                    "channel": ch,
                    "label": label,
                    "rect": rect,
                })
        self._register_btns()
        self.update()

    def _register_btns(self) -> None:
        """按当前状态重登记键层：绘制与点击读同一份，首帧即正确。"""
        self._btn.clear()
        self._btn.add("prefs", SETTINGS_RECT)
        for i, chip in enumerate(self._quick):
            self._btn.add(f"quick:{i}", chip["rect"])

    def _quick_hit(self, pos) -> int:
        for i, chip in enumerate(self._quick):
            if chip["rect"].contains(pos):
                return i
        return -1

    def _toggle_mode(self, mode: str) -> None:
        self._mode = "master" if mode != "recovery" else "recovery"
        self._error = ""
        rec = self._mode == "recovery"
        self._door.caption = "R E C O V E R Y   C O D E" if rec else "M A S T E R   P A S S W O R D"
        self._door.placeholder = "粘贴或输入救援码" if rec else "输入主密码"
        self._door.clear()
        self._door.setFocus()
        self.update()

    def mousePressEvent(self, e) -> None:
        pos = e.position().toPoint()
        # 唯一闸门：禁用的键在这里就被吃掉，下面只放行启用态按钮
        key = self._btn.press(pos)
        if key is not None:
            if key == "prefs":
                self.prefs.emit()
                return
            if key.startswith("quick:"):
                qi = int(key.split(":", 1)[1])
                self._quick_idx = qi
                self.quick_unlock.emit(self._quick[qi]["channel"])
                return
        # 非按钮热区：文本链接（救援码 / 新建库）保留原有行为
        if self._new_vault_rect().contains(pos):
            self.new_vault.emit()
            return
        if self._recovery_ok and RECOVERY_LINK.contains(pos):
            self._toggle_mode("master" if self._mode == "recovery" else "recovery")
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        pos = e.position().toPoint()
        if self._btn.hot(pos):
            self.update()
        qi = self._quick_hit(pos)
        self._quick_hover = self._quick[qi]["channel"] if qi >= 0 else None
        hv = self._new_vault_rect().contains(pos)
        if hv != self._new_vault_hover:
            self._new_vault_hover = hv
            self.update()
        super().mouseMoveEvent(e)

    def leaveEvent(self, e) -> None:
        if self._btn.leave():
            self.update()
        self._quick_hover = None
        self._new_vault_hover = False
        super().leaveEvent(e)

    def keyPressEvent(self, e) -> None:
        # 键盘可达：Tab 在快捷入口之间循环，回车触发当前入口；其余按键交回父类
        if e.key() == Qt.Key.Key_Escape and self._mode == "phone":
            self._toggle_mode("master")
            return
        if e.key() == Qt.Key.Key_Tab and self._quick:
            self._quick_idx = (self._quick_idx + 1) % len(self._quick)
            self.setFocus(Qt.FocusReason.TabFocusReason)
            self.update()
            return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._quick_idx >= 0:
            chip = self._quick[self._quick_idx]
            self.quick_unlock.emit(chip["channel"])
            return
        super().keyPressEvent(e)

    def _set_error(self, msg: str) -> None:
        self._error = msg
        self._door.flash_error()
        self._door.clear()
        # 键帽灯管同步转红，和盘面一起褪
        self._unlock_btn.set_alert(True)
        QTimer.singleShot(900, lambda: self._unlock_btn.set_alert(False))
        self.update()

    def show_error(self, msg: str = "主密码不对") -> None:
        self._set_error(msg)

    def set_meta(self, backup_text: str | None = None,
                 autolock_min: int | None = None) -> None:
        """底部三条仪表吃真数据（锁屏态也能显示，不用解开库）。"""
        if backup_text is not None:
            self._backup_text = backup_text
        if autolock_min is not None:
            self._autolock_min = int(autolock_min)
        if not getattr(self, "_is_unlocked", False):
            self.reset(repaint=False)
        self.update()

    def _gauge_items(self, unlocked: bool) -> list:
        auto = f"{self._autolock_min}:00" if self._autolock_min else "—"
        if unlocked:
            return [("库状态", "已解锁", C_GLOW),
                    ("上次备份", self._backup_text, C_TEXT_DIM),
                    ("自动锁定", auto, C_TEXT_DIM)]
        return [("库状态", "已锁", C_DANGER),
                ("上次备份", self._backup_text, C_TEXT_DIM),
                ("自动锁定", auto, C_TEXT_DIM)]

    def show_ok(self) -> None:
        self._error = ""
        self._bar.set_state(False, "已解锁", C_GLOW)
        self._is_unlocked = True
        self._gauges.set_items(self._gauge_items(True))
        self.update()

    def reset(self, repaint: bool = True) -> None:
        """从列表屏退回来时回到干净锁定态。"""
        self._error = ""
        self._mode = "master"
        self._door.clear()
        self._bar.set_state(True, "已锁定", C_DANGER)
        self._is_unlocked = False
        self._gauges.set_items(self._gauge_items(False))
        if repaint:
            self._door.setFocus()
            self.update()

    # ---- 绘制 ----
    def paintEvent(self, e) -> None:
        self._register_btns()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), C_DEEP)
        paint_vignette(p, self.rect(), strength=150)

        # 标题区
        p.setFont(font_ui(30, 800))
        p.setPen(C_TEXT)
        p.drawText(40, 82, "密码保险柜")

        p.setFont(font_ui(15, 500))
        p.setPen(C_TEXT_OFF)
        p.drawText(40, 108, "本地加密 · 不联网")

        # 右上「设置」小牌：还没输主密码也能切语言、看版本
        paint_btn(p, SETTINGS_RECT, "设置", font=font_ui(13, 600), radius=5,
                  state=self._btn.state("prefs"))

        # 密码提示：解锁前就要看得见，所以是明文存在 ui.json 里的一行
        if self._hint:
            p.setFont(font_ui(14, 500))
            p.setPen(C_TEXT_DIM)
            p.drawText(QRect(40, 96, 680, 20),
                       Qt.AlignmentFlag.AlignRight, f"提示：{self._hint}")

        # 门板
        paint_door(p, DOOR)

        # 门板下沿落到台面的反光：紧贴板底一条淡光，板子才像坐在台面上
        bounce = QLinearGradient(0, DOOR.bottom() + 2, 0, DOOR.bottom() + 48)
        bounce.setColorAt(0.0, QColor(126, 146, 172, 30))
        bounce.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(bounce))
        p.drawRect(QRect(DOOR.left() + 6, DOOR.bottom() + 2, DOOR.width() - 12, 44))

        # 状态灯板：左侧指示灯（灯座 + 灯芯，和列表右上「已解锁」键同款），右侧状态字
        p.fillRect(PLAQUE, C_DEEP)
        paint_inset(p, PLAQUE, depth=2, radius=3)
        if self._error:
            lamp_col = C_GLOW_RED          # 错误：红
        elif self._door.text:
            lamp_col = C_GLOW              # 就绪（已输入）：绿
        else:
            lamp_col = C_TEXT_OFF          # 锁定（空密码）：灰
        if self._error:
            status_text = self._error
        elif self._mode == "phone":
            status_text = "PHONE · 输入手机验证码"
        elif self._mode == "recovery":
            status_text = "RECOVERY · 输入救援码"
        else:
            status_text = "READY · 等待主密码"
        lamp_r = 10
        gap = 12
        f_state = font_ui(15, 600)
        tw = QFontMetrics(f_state).horizontalAdvance(status_text)
        total = lamp_r * 2 + gap + tw
        lx = PLAQUE.center().x() - total // 2 + lamp_r
        cy = PLAQUE.center().y()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 195))
        p.drawEllipse(QPoint(lx, cy), lamp_r, lamp_r)
        paint_glow_dot(p, lx, cy, r=5, color=lamp_col, spread=12)
        p.setFont(f_state)
        p.setPen(lamp_col)
        p.drawText(QRect(lx + lamp_r + gap, PLAQUE.top(), tw + 2, PLAQUE.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   status_text)

        p.setFont(font_ui(15, 700 if self._caps else 500))
        p.setPen(C_GLOW_RED if self._caps else C_TEXT_OFF)
        if self._mode == "recovery":
            p.drawText(0, 906, 760, 22, Qt.AlignmentFlag.AlignHCenter,
                       "24 位字母数字 · 横线可省略 · 救援码不解锁时长限制")
        elif self._mode == "phone":
            p.drawText(0, 906, 760, 22, Qt.AlignmentFlag.AlignHCenter,
                       "手机验证器 6 位码 · 30 秒换一次 · 错 3 次锁该通道")
        else:
            p.drawText(0, 906, 760, 22, Qt.AlignmentFlag.AlignHCenter,
                       "大写锁定开着 · 密码会被输成大写" if self._caps
                       else "Ctrl+V 粘贴 · Esc 清空 · 连续错 3 次停手")

        # 快捷解锁入口：只有已开启且可用的通道才出现
        for i, chip in enumerate(self._quick):
            rect = chip["rect"]
            active = (self._quick_idx == i or self._quick_hover == chip["channel"])
            paint_btn(p, rect, chip["label"], accent=active,
                      font=font_ui(15, 700), radius=2,
                      state=self._btn.state(f"quick:{i}"))

        # 救援码入口：只有库真设了救援码才出现，平时不占视线
        if self._recovery_ok:
            hot = self._mode == "recovery"
            p.setFont(font_ui(14, 600))
            p.setPen(C_GLOW if hot else C_TEXT_DIM)
            p.drawText(RECOVERY_LINK, Qt.AlignmentFlag.AlignCenter,
                       "← 返回主密码解锁" if hot else "忘记主密码？用救援码解锁")

        # 多库入口：同一台机器上给另一个人建一个自己的库；悬停才出下划线
        link_rect = self._new_vault_rect()
        link_font = font_ui(15, 600)
        link_font.setUnderline(self._new_vault_hover)
        p.setFont(link_font)
        p.setPen(C_GLOW if self._new_vault_hover else C_TEXT_DIM)
        p.drawText(link_rect, Qt.AlignmentFlag.AlignCenter,
                   "＋ 新建一个保险柜（给家里另一个人用）")

        # 门板内：库元信息 —— 两列紧凑表：标签右对齐到同一 x，值左对齐到同一 x，
        # 整组水平居中，行距 8
        meta = (("VAULT", (f"{self._vault_count} 个库 · 密码决定进哪个"
                           if self._vault_count > 1 else "vault.pvault")),
                ("CIPHER", "AES-256-GCM"),
                ("KDF", "Argon2id · 本机"))
        label_right = 348
        value_left = 384
        for i, (k, v) in enumerate(meta):
            yy = 932 + i * 28
            p.setFont(font_num(15, 600))
            p.setPen(C_TEXT_DIM)
            p.drawText(QRect(0, yy, label_right, 20),
                       Qt.AlignmentFlag.AlignRight, k)
            p.setFont(font_num(15))
            p.setPen(C_TEXT)
            p.drawText(QRect(value_left, yy, 380, 20),
                       Qt.AlignmentFlag.AlignLeft, v)

        # 门板下沿规格刻字：只留 SN（左）与版本号（右），两端让开四角铆钉；
        # 联网/版本口径归底部状态栏
        inner = DOOR.adjusted(10, 10, -10, -10)
        row_y = DOOR.bottom() - 34
        p.setFont(font_num(15))
        p.setPen(C_TEXT_OFF)
        p.drawText(QRect(inner.left() + 30, row_y, 300, 20),
                   Qt.AlignmentFlag.AlignLeft, "SN  PWM-0001")
        p.drawText(QRect(inner.right() - 330, row_y, 300, 20),
                   Qt.AlignmentFlag.AlignRight, VERSION_TEXT)

        # 底部对称条：和顶部状态条呼应，收掉窗口下沿的空白
        p.fillRect(QRect(0, 1300, 760, 40), C_DEEP)
        p.setPen(QPen(C_EDGE_HI, 1))
        p.drawLine(0, 1300, 760, 1300)

        p.setFont(font_num(12))
        p.setPen(C_TEXT_OFF)
        p.drawText(20, 1325, "PWM VAULT · LOCAL ONLY")
        p.drawText(QRect(0, 1300, 740, 40),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   "未联网")
        p.drawText(QRect(0, 1300, 760, 40), Qt.AlignmentFlag.AlignCenter,
                   VERSION_TEXT)

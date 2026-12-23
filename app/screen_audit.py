"""安全检查：弱密码、多处重复、一年没改。

密码管理器真正该替用户盯的三件事。全部在本机算，不外传、不联网，
也不写进库（纯展示），所以不存在"审计结果被人拿走"的问题。
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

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
PAD = 28
LIST_TOP = 320          # 相对面板顶部
ROW_H = 62
ROW_GAP = 8
VISIBLE = 8
CHROME_H = 150          # 面板底部的提示 + 关闭键那一块

WEAK_MAX = 2            # 强度 <= 2 算弱
STALE_DAYS = 365        # 超过一年没改

_REASON_COLORS = {"已过期": C_DANGER, "弱密码": C_DANGER, "多处重复": C_WARN,
                  "快到期": QColor("#D9A441"), "一年没改": QColor("#9DBEE8")}
DUE_DAYS = 30           # 30 天内到期算"该动手了"


def _strength(pwd: str) -> int:
    """和编辑面板同一套口径（长度/大小写/数字/符号）。"""
    try:
        from screen_edit import strength_of

        return int(strength_of(pwd))
    except Exception:
        n = len(pwd or "")
        return 0 if n < 8 else 1


def _age_days(stamp: str, now: datetime) -> Optional[int]:
    raw = str(stamp or "").strip()
    if not raw:
        return None
    try:
        then = datetime.fromisoformat(raw)
    except Exception:
        return None
    if then.tzinfo is not None and now.tzinfo is None:
        then = then.replace(tzinfo=None)
    elif then.tzinfo is None and now.tzinfo is not None:
        now = now.replace(tzinfo=None)
    return max(0, (now - then).days)


def audit_entries(entries: list[dict], now: Optional[datetime] = None) -> list[dict]:
    """算出所有"该看看"的条目。返回 [{id,title,account,reasons,sameAs,ageDays}]。"""
    now = now or datetime.now()
    live = [e for e in entries if isinstance(e, dict) and not e.get("deletedAt")]
    groups: dict[str, list[str]] = {}
    for e in live:
        pwd = e.get("password") or ""
        if pwd:
            groups.setdefault(pwd, []).append(str(e.get("id") or ""))

    out: list[dict] = []
    for e in live:
        pwd = e.get("password") or ""
        reasons: list[str] = []
        same = 0
        if pwd:
            if _strength(pwd) <= WEAK_MAX:
                reasons.append("弱密码")
            peers = groups.get(pwd) or []
            if len(peers) >= 2:
                reasons.append("多处重复")
                same = len(peers)

        updated = e.get("updatedAt") or e.get("createdAt") or ""
        age = _age_days(updated, now)
        if age is not None and age >= STALE_DAYS:
            reasons.append("一年没改")

        # 到期：填了到期日的条目，过期 / 30 天内都算"该换密码了"
        due = -1
        try:
            from expiry import days_left

            _d = days_left(e.get("expiresAt"), now.date())
        except Exception:
            _d = None
        if _d is not None:
            due = _d
            if _d < 0:
                reasons.append("已过期")
            elif _d <= DUE_DAYS:
                reasons.append("快到期")

        if reasons:
            out.append({"id": str(e.get("id") or ""),
                        "title": str(e.get("title") or "未命名"),
                        "account": str(e.get("account") or ""),
                        "reasons": reasons,
                        "sameAs": same,
                        "dueDays": due,
                        "ageDays": age if age is not None else -1})

    rank = {"已过期": 0, "弱密码": 1, "多处重复": 2, "快到期": 3, "一年没改": 4}
    # 按"最严重的那一条"排，而不是按写入顺序：
    # 已过期但密码也弱的一条，得排在只弱不过期的那条前面
    out.sort(key=lambda r: (min(rank.get(x, 9) for x in r["reasons"]),
                            -r["sameAs"], r["title"]))
    return out


def summarize(rows: list[dict], total: int) -> dict:
    weak = sum(1 for r in rows if "弱密码" in r["reasons"])
    dup = sum(1 for r in rows if "多处重复" in r["reasons"])
    stale = sum(1 for r in rows if "一年没改" in r["reasons"])
    expired = sum(1 for r in rows if "已过期" in r["reasons"])
    soon = sum(1 for r in rows if "快到期" in r["reasons"])
    return {"total": total, "weak": weak, "dup": dup, "stale": stale,
            "expired": expired, "soon": soon, "due": expired + soon,
            "flagged": len(rows)}


class SecurityPanel(QWidget):
    pick = Signal(str)        # 想看某条 → 传 entry id（主窗口去选中它）
    closed = Signal()

    def __init__(self, vault=None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._vault = vault
        self._scroll = 0
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._btn = BtnLayer()

    # ---------------------------------------------------------------- 数据
    def set_vault(self, vault) -> None:
        self._vault = vault
        self._scroll = 0
        self.update()

    def entries(self) -> list[dict]:
        if self._vault is None:
            return []
        try:
            return list(self._vault.entries())
        except Exception:
            return []

    def rows(self) -> list[dict]:
        return audit_entries(self.entries())

    def stats(self) -> dict:
        return summarize(self.rows(), len(self.entries()))

    def breach(self) -> dict:
        """离线弱口令比对：本地规则语料，不联网、不落库。"""
        try:
            import breach

            return breach.check_entries(self.entries())
        except Exception:
            return {"hits": [], "total": 0}

    # ---------------------------------------------------------------- 几何
    def _panel(self) -> QRect:
        """有 4 条就别撑满一屏；一条没有也给个像样的空态框。"""
        n = len(self.rows())
        if n == 0:
            h = 620
        else:
            h = LIST_TOP + min(n, VISIBLE) * (ROW_H + ROW_GAP) + CHROME_H
            h = max(620, min(1040, h))
        return QRect(48, (H - h) // 2, 664, h)

    @property
    def PANEL(self) -> QRect:
        return self._panel()

    def _max_scroll(self) -> int:
        return max(0, len(self.rows()) - VISIBLE)

    def _row_rect(self, i: int) -> QRect:
        pan = self.PANEL
        return QRect(pan.left() + PAD, pan.top() + LIST_TOP + i * (ROW_H + ROW_GAP),
                     pan.width() - PAD * 2, ROW_H)

    def _hit_row(self, pos) -> int:
        for i in range(min(VISIBLE, len(self.rows()) - self._scroll)):
            if self._row_rect(i).contains(pos):
                return i
        return -1

    @property
    def CLOSE_BTN(self) -> QRect:
        pan = self.PANEL
        return QRect(pan.right() - PAD - 220, pan.bottom() - 16 - 46, 220, 46)

    # ---------------------------------------------------------------- 事件
    def mouseMoveEvent(self, e) -> None:
        if self._btn.hot(e.position().toPoint()):
            self.update()

    def leaveEvent(self, e) -> None:
        if self._btn.leave():
            self.update()

    def mousePressEvent(self, e) -> None:
        p = e.position().toPoint()
        key = self._btn.press(p)
        if key is None:
            i = self._hit_row(p)
            if i >= 0:
                row = self.rows()[self._scroll + i]
                if row.get("id"):
                    self.pick.emit(str(row["id"]))
                return
            if not self.PANEL.contains(p):
                self.closed.emit()
            return
        if key == "close":
            self.closed.emit()

    def wheelEvent(self, e) -> None:
        step = -1 if e.angleDelta().y() > 0 else 1
        self._scroll = max(0, min(self._max_scroll(), self._scroll + step))
        self.update()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.closed.emit()
        elif e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if e.key() == Qt.Key.Key_Down else -1
            self._scroll = max(0, min(self._max_scroll(), self._scroll + step))
            self.update()

    # ---------------------------------------------------------------- 绘制
    def paintEvent(self, e) -> None:
        pan = self.PANEL
        self._btn.clear()
        self._btn.add("close", self.CLOSE_BTN)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)
        paint_panel(p, pan, radius=3, base_hex="#1A1D22")

        rows = self.rows()
        st = summarize(rows, len(self.entries()))
        top = pan.top()

        p.setFont(font_ui(23, 700))
        p.setPen(C_TEXT)
        p.drawText(QRect(pan.left() + PAD, top + 34, pan.width() - PAD * 2, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "安全检查")
        p.setFont(font_ui(15, 400))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(pan.left() + PAD, top + 66, pan.width() - PAD * 2, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"看了 {st['total']} 条，{st['flagged']} 条值得动一下；都在本机算，不上传")

        # 页头下双线：上 #33383F 1px，下 #070909 1px
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(pan.left() + PAD, top + 96, pan.right() - PAD, top + 96)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawLine(pan.left() + PAD, top + 97, pan.right() - PAD, top + 97)

        # 四块读数
        cards = [("到期", st["due"], C_DANGER if st["expired"] else QColor("#D9A441"),
                  "过期或 30 天内"),
                 ("弱密码", st["weak"], C_DANGER, "强度不够"),
                 ("多处重复", st["dup"], C_WARN, "一泄全露"),
                 ("一年没改", st["stale"], QColor("#9DBEE8"), "建议换掉")]
        cw = (pan.width() - PAD * 2 - 16 * 3) // 4
        for i, (lab, val, col, note) in enumerate(cards):
            r = QRect(pan.left() + PAD + i * (cw + 16), top + 116, cw, 124)
            paint_inset(p, r, depth=3, radius=3)
            # 三段等距：标签 16 → 数值 44 → 副文案 92，段间 8px
            p.setFont(font_ui(15, 600))
            p.setPen(C_TEXT_OFF)
            p.drawText(QRect(r.left() + 14, r.top() + 16, r.width() - 28, 20),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lab)
            p.setFont(font_ui(27, 800))
            p.setPen(col if val else C_TEXT_DIM)
            p.drawText(QRect(r.left() + 14, r.top() + 44, r.width() - 28, 40),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"{val:02d}")
            p.setFont(font_ui(15, 400))
            p.setPen(C_TEXT_OFF)
            p.drawText(QRect(r.left() + 14, r.top() + 92, r.width() - 24, 24),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, note)

        # ---- 离线弱口令比对（本地规则语料，不联网、不落库）----
        br = self.breach()
        by = top + 256
        p.setFont(font_ui(12, 700))
        p.setPen(C_TEXT_DIM)
        p.drawText(pan.left() + PAD, by, "离线弱口令比对")
        count_txt = f"命中 {br['total']} 条"
        p.setFont(font_ui(12, 700))
        p.setPen(C_DANGER if br["total"] else C_GLOW)
        p.drawText(pan.right() - PAD - p.fontMetrics().horizontalAdvance(count_txt),
                   by, count_txt)
        p.setFont(font_ui(11))
        p.setPen(C_TEXT_OFF)
        if br["hits"]:
            labels = [f"{h['title']} · {h['category']}" for h in br["hits"][:3]]
            p.drawText(pan.left() + PAD, by + 22, "、".join(labels))
        else:
            p.drawText(pan.left() + PAD, by + 22,
                       "本地比对 · 不联网 · 规则生成语料，覆盖有限")

        p.setFont(font_ui(12, 700))
        p.setPen(C_TEXT_DIM)
        p.drawText(pan.left() + PAD, top + LIST_TOP - 18, "逐条看看")
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(pan.left() + PAD, top + LIST_TOP - 8, pan.right() - PAD, top + LIST_TOP - 8)

        if not rows:
            p.setFont(font_ui(17, 700))
            p.setPen(C_GLOW)
            p.drawText(QRect(pan.left(), top + LIST_TOP + 60, pan.width(), 40),
                       Qt.AlignmentFlag.AlignCenter, "这一遍没什么可挑的")
            p.setFont(font_ui(12))
            p.setPen(C_TEXT_OFF)
            p.drawText(QRect(pan.left(), top + LIST_TOP + 104, pan.width(), 24),
                       Qt.AlignmentFlag.AlignCenter,
                       "没有弱密码、没有重复，也没到期的")
        else:
            for i in range(min(VISIBLE, len(rows) - self._scroll)):
                row = rows[self._scroll + i]
                r = self._row_rect(i)
                paint_inset(p, r, depth=2, radius=3)

                p.setFont(font_ui(16, 700))
                p.setPen(C_TEXT)
                p.drawText(QRect(r.left() + 14, r.top() + 8, r.width() - 260, 22),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           row["title"])
                p.setFont(font_num(11))
                p.setPen(C_TEXT_OFF)
                note = row.get("account") or "—"
                if row.get("sameAs", 0) >= 2:
                    note += f"   同一密码用在 {row['sameAs']} 处"
                p.drawText(QRect(r.left() + 14, r.top() + 32, r.width() - 260, 20),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, note)

                x = r.right() - 12
                for reason in reversed(row["reasons"]):
                    p.setFont(font_ui(12, 700))
                    tw = p.fontMetrics().horizontalAdvance(reason)
                    box = QRect(x - tw - 20, r.center().y() - 13, tw + 20, 26)
                    paint_panel(p, box, radius=2, base_hex="#23282F")
                    p.setPen(_REASON_COLORS.get(reason, C_TEXT_DIM))
                    p.drawText(box, Qt.AlignmentFlag.AlignCenter, reason)
                    x = box.left() - 8

        # 底部
        if rows:
            p.setFont(font_ui(12))
            p.setPen(C_TEXT_OFF)
            tip = "点一条就回列表选中它"
            if len(rows) > VISIBLE:
                tip += f" · 共 {len(rows)} 条，滚轮往下看"
            p.drawText(QRect(pan.left() + PAD, pan.bottom() - 140,
                             pan.width() - PAD * 2 - 240, 24),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, tip)

        c = self.CLOSE_BTN
        paint_btn(p, c, "关闭", font=font_ui(17, 700), text_color=C_TEXT_DIM,
                  state=self._btn.state("close"))
        p.end()

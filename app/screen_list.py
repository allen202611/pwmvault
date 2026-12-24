"""列表屏（S0）：竖屏 760×1340，全自绘。

结构（规格 §3.2）：
    顶部 56px   内凹搜索槽（左置自绘放大镜）+ 右侧「锁定」键
    主体       单列折叠树：父=站点、子=身份，行高 64
    底部 72px   打开 / 复制 / 新建 / 设置 四个等宽键

质感全部复用 ui_theme 的拉丝钢、内凹边、铆钉门板与仪表；唯一彩色是安全绿。
数据是内置假数据，S0 不接真实 vault —— 本文件不改动任何既有模块。

自测：
    python screen_list.py --out=shots/list_v1.png
    python screen_list.py --out=... --empty        空态
    python screen_list.py --out=... --collapsed    首组折叠
    python screen_list.py --out=... --crop         额外导出三张 1:1 局部图
"""
from __future__ import annotations

import copy
import math
import os
import re
import sys

from version import DISPLAY as VERSION_TEXT  # noqa: E402
from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPolygon,
)
from PySide6.QtWidgets import QApplication, QWidget

from ui_theme import (
    C_DANGER,
    C_DEEP,
    C_EDGE_LO,
    C_GLOW,
    C_OK,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    C_WARN,
    FONT_UI,
    L_AUX,
    L_BODY,
    L_EMPH,
    brushed_metal,
    font_num,
    font_px,
    font_ui,
    paint_bevel,
    paint_btn,
    paint_door,
    paint_gauge,
    paint_glow_dot,
    paint_glow_line,
    paint_state_key,
    paint_inset,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

from expiry import days_left as _days_left
from expiry import is_urgent as _exp_urgent
from expiry import label as _exp_label

import doc_types
import photos


def _badge_font(size: int, weight: int = 700):
    """称号用 HarmonyOS Sans SC（和巧手一致）；没装就退到界面主字体，不掉字。"""
    f = font_ui(size, weight)
    try:
        f.setFamilies(["HarmonyOS Sans SC", FONT_UI])
    except Exception:
        pass
    return f
import doc_rows

# 本屏证件类词条并入 i18n 词典（幂等）
doc_rows.register_i18n()

# --------------------------------------------------------------------------
# 几何（8px 栅格）
# --------------------------------------------------------------------------
W, H = 760, 1340

HEADER_H = 56
# 顶栏从左到右：新建 · 搜索槽 · 设置 · 锁定态键（统一 44 高、垂直居中）
NEW_TOP = QRect(12, 6, 96, 44)
SEARCH = QRect(116, 6, 382, 44)
GEAR_TOP = QRect(502, 6, 92, 44)
LOCK_BTN = QRect(590, 6, 152, 44)

DOOR = QRect(24, 76, 712, 1256)          # 76 .. 1332，下沿贴住窗口底部
ROWS_X, ROWS_W, ROWS_Y = 44, 672, 156
ROW_H = 64
GROUP_GAP = 12

DETAIL = QRect(56, 830, 648, 224)
GAUGE_Y, GAUGE_H = 1072, 90

# 列表可视区：详情卡以上，超出就滚（不画滚动条，滚轮/方向键推）
# 上沿让出标签筛选排（28px + 间距），标签片与行互不压
TAG_ROW_H = 28
# 标签排右侧那枚“一键展开/收起”：与药丸同高 28、同一水平中线
EXPAND_BTN = QRect(ROWS_X + ROWS_W - 104, ROWS_Y, 104, 28)
VIEW = QRect(ROWS_X - 4, ROWS_Y + TAG_ROW_H + 10, ROWS_W + 8,
             DETAIL.top() - 12 - (ROWS_Y + TAG_ROW_H + 10))

# 详情卡底部动作键：打开网站 / 复制密码；条目有改过密码时再多一个「历史」，三个等宽
CARD_BTN_W, CARD_BTN_H, CARD_BTN_GAP = 300, 46, 16
CARD_BTNS_Y = DETAIL.top() + 174
OPEN_BTN = QRect(DETAIL.left() + 16, CARD_BTNS_Y, CARD_BTN_W, CARD_BTN_H)
COPY_BTN = QRect(OPEN_BTN.right() + CARD_BTN_GAP, CARD_BTNS_Y,
                 CARD_BTN_W, CARD_BTN_H)
CARD_BTN_NARROW = 200

NEW_BTN = QRect(W // 2 - 116, 860, 232, 56)

# 详情卡 PASSWORD 读数那块（点一下临时显形）
REVEAL_HIT = QRect(DETAIL.left() + 154, DETAIL.top() + 100, 250, 30)
USER_HIT = QRect(DETAIL.left() + 104, DETAIL.top() + 70, 300, 28)   # 账号读数：点一下复制
TOTP_HIT = QRect(DETAIL.right() - 226, DETAIL.top() + 28, 210, 32)   # 验证码：点一下复制

# --------------------------------------------------------------------------
# 假数据：3 个站点 / 共 6 个身份
# --------------------------------------------------------------------------
SITES = [
    {
        "name": "GitHub",
        "stamp": "G",
        "domain": "github.com",
        "expanded": True,
        "items": [
            {"label": "工作号", "user": "alex.chen@corp.dev",
             "len": 18, "strength": 4, "updated": "2026-12-18"},
            {"label": "个人号", "user": "alexchen85@mail.com",
             "len": 12, "strength": 3, "updated": "2026-11-02"},
        ],
    },
    {
        "name": "阿里云",
        "stamp": "A",              # 站点首字母取拼音首写，比在 32px 方块里砸汉字清楚
        "domain": "account.aliyun.com",
        "expanded": True,
        "items": [
            {"label": "主账号", "user": "alex_chen",
             "len": 24, "strength": 4, "updated": "2026-12-11"},
            {"label": "RAM 子账号", "user": "ops-alex",
             "len": 32, "strength": 4, "updated": "2026-10-27"},
        ],
    },
    {
        "name": "招商银行",
        "stamp": "Z",
        "domain": "cmbchina.com",
        "expanded": True,
        "items": [
            {"label": "网银", "user": "6225 **** 8890",
             "len": 10, "strength": 3, "updated": "2026-09-30"},
            {"label": "手机银行", "user": "130 **** 1123",
             "len": 8, "strength": 2, "updated": "2026-08-14"},
        ],
    },
]

STRENGTH_TEXT = {1: "弱", 2: "中", 3: "较强", 4: "强"}


# 银行卡掩码：默认只露末四位，成组显示（**** **** **** 1234）
def mask_card_number(number: str) -> str:
    digits = re.sub(r"\D", "", str(number or ""))
    if not digits:
        return ""
    tail = digits[-4:] if len(digits) >= 4 else digits
    if len(digits) <= 4:
        return "*" * len(digits) + " " + tail if len(digits) > 1 else "****"
    head_groups = ["****", "****", "****"]
    return " ".join(head_groups[:3]) + " " + tail


def mask_card_cvv(cvv: str) -> str:
    digits = re.sub(r"\D", "", str(cvv or ""))
    return "•" * len(digits) if digits else ""


def mask_login(value: str) -> str:
    """登录方式在列表/详情里只露掩码。

    邮箱 a***@qq.com、手机 138****1234、用户名 le***7。
    列表页是"扫一眼"的地方，明文账号不该整屏摆着。
    """
    v = str(value or "").strip()
    if not v:
        return "—"
    if "@" in v:
        name, _, host = v.partition("@")
        return f"{(name[:1] or '*')}***@{host}"
    digits = re.sub(r"\D", "", v)
    if len(digits) >= 7 and len(digits) >= len(v) - 4:
        return f"{digits[:3]}****{digits[-4:]}"
    if len(v) <= 2:
        return (v[:1] or "*") + "***"
    return f"{v[:2]}***{v[-1]}"


# --------------------------------------------------------------------------
# 真实条目 → 站点树（把 pwm-v2 的 entries 映射成上面这套显示结构）
# 只做显示映射，不碰加密、不写库。
# --------------------------------------------------------------------------
_TEMPLATE_LABEL = {"login": "默认", "app": "应用", "card": "卡片",
                   "note": "备注", "key": "密钥"}


def _domain_of(entry: dict) -> str:
    url = (entry.get("url") or "").strip()
    if url:
        host = re.sub(r"^[a-zA-Z]+://", "", url).split("/")[0].split(":")[0]
        return host.lower() or "本机"
    for t in entry.get("targets") or []:
        v = str(t.get("value") or "")
        if t.get("type") == "domain" and v:
            return v.lower()
    return "本机"


def _stamp_of(name: str, domain: str, entry: dict) -> str:
    """32px 方块里压一个字符：优先域名/目标里的 ASCII 首字母，中文才回落首字。"""
    if domain and domain != "本机":
        parts = [p for p in domain.split(".") if p and p.lower() != "www"]
        first = re.sub(r"^[^A-Za-z0-9]+", "", parts[0]) if parts else ""
        if first:
            return first[0].upper()
    for t in entry.get("targets") or []:
        v = re.sub(r"^[^A-Za-z0-9]+", "", str(t.get("value") or ""))
        if v:
            return v[0].upper()
    for ch in name:
        if ch.isascii() and ch.isalnum():
            return ch.upper()
    return name[0] if name else "?"


def _strength_of(password: str) -> int:
    n = len(password or "")
    kinds = 0
    for pat in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"):
        if re.search(pat, password or ""):
            kinds += 1
    score = 0
    if n >= 8:
        score += 1
    if n >= 12:
        score += 1
    if n >= 16:
        score += 1
    if kinds >= 3:
        score += 1
    return max(1, min(4, score))


def _draw_hit(p: QPainter, x: int, y: int, text: str, q: str, pen) -> None:
    """把搜索命中的那一段用安全绿标出来，其余照旧。q 已小写。"""
    if not q or not text:
        p.setPen(pen)
        p.drawText(x, y, text)
        return
    i = text.lower().find(q)
    if i < 0:
        p.setPen(pen)
        p.drawText(x, y, text)
        return
    fm = QFontMetrics(p.font())
    pre, hit, post = text[:i], text[i:i + len(q)], text[i + len(q):]
    p.setPen(pen)
    p.drawText(x, y, pre)
    x2 = x + fm.horizontalAdvance(pre)
    p.setPen(C_GLOW)
    p.drawText(x2, y, hit)
    x3 = x2 + fm.horizontalAdvance(hit)
    p.setPen(pen)
    p.drawText(x3, y, post)


def _ident_count(entry: dict) -> int:
    """这条有几种登录方式（只有账号的老条目就是 1 种）。"""
    try:
        import logins
        return logins.count(entry)
    except Exception:
        return 1


def _logins_view(entry: dict) -> list[dict]:
    """附加登录方式的显示形态：[{kind, value(已掩码)}]，主账号不在里面。"""
    try:
        import logins
        return [{"kind": str(it.get("kind") or logins.guess(it.get("value"))),
                 "value": mask_login(it.get("value"))}
                for it in logins.extras(entry)]
    except Exception:
        return []


def _logins_query(entry: dict) -> str:
    """附加登录方式的原文（只给搜索用，不显示）。"""
    try:
        import logins
        return " ".join(f"{it.get('kind') or ''} {it.get('value') or ''}"
                        for it in logins.extras(entry)).strip().lower()
    except Exception:
        return ""


def sites_from_entries(entries: list[dict]) -> list[dict]:
    """同名站点合到一棵树下；标题末尾括号里的内容当身份标签。"""
    order: list = []
    buckets: dict = {}

    for e in entries or []:
        if e.get("deletedAt"):
            continue
        title = (e.get("title") or "").strip() or "(未命名)"
        m = re.search(r"[（(]([^）)]*)[）)]\s*$", title)
        base = (title[:m.start()].strip() if m else title) or title
        suffix = m.group(1).strip() if m else ""
        tmpl = e.get("template") or "login"
        is_doc = doc_types.is_doc(tmpl)

        # 证件类不成组：一张证就是一行，标题重名也各占一行
        node_key = ("doc", str(e.get("id") or title)) if is_doc else ("site", base)
        node = buckets.get(node_key)
        if node is None:
            domain = _domain_of(e)
            node = {
                "name": base,
                "stamp": _stamp_of(base, domain, e),
                "domain": domain,
                "expanded": True,
                "doc_root": is_doc,
                "items": [],
            }
            buckets[node_key] = node
            order.append(node_key)

        password = e.get("password") or ""
        vals = doc_rows.doc_vals(e) if is_doc else {}
        if suffix:
            label = suffix
        elif node["items"]:
            label = f"账号 {len(node['items']) + 1}"
        else:
            label = _TEMPLATE_LABEL.get(tmpl, "默认")
        # 证件类：主行标题 / 第二行（持有人 · 掩码号码）走 doc_rows 口径
        if is_doc:
            label = doc_rows.row_title(e, vals)

        note_line = (e.get("notes") or "").strip().splitlines()
        # 银行卡条目：账号槽放掩码卡号，行上只露银行 / 持卡人 / 末四位
        card = e.get("card") or {}
        bank = str(card.get("bank") or "").strip()
        holder = str(card.get("holder") or "").strip()
        if tmpl == "card":
            masked = mask_card_number(card.get("number"))
            user_text = masked or holder or "—"
            card_user = holder or bank
        elif is_doc:
            user_text = doc_rows.row_subline(tmpl, vals)
            card_user = ""
        else:
            user_text = e.get("account") or (note_line[0][:28] if note_line else "—")
            card_user = ""
        node["items"].append({
            "label": label,
            "user": user_text,
            # 附加登录方式（邮箱/手机/用户名，密码共用）：列表行与详情卡都要看得见
            "logins": _logins_view(e) if (not is_doc and tmpl != "card") else [],
            "logins_q": _logins_query(e) if (not is_doc and tmpl != "card") else "",
            "len": len(password),
            "strength": _strength_of(password),
            "updated": (e.get("updatedAt") or "")[:10],
            "id": e.get("id"),
            "idents": _ident_count(e),     # 这条有几种登录方式：邮箱/手机/用户名
            "totp": (e.get("totp") or "").strip(),
            "fav": bool(e.get("fav")),
            "hist": len([h for h in (e.get("history") or []) if isinstance(h, dict)]),
            # 备注不显示在行上，但参与搜索：注释里写过"备用企业邮箱"也该搜得到
            "note": (e.get("notes") or "").lower(),
            # 到期：只在这里算一次，行上和详情卡共用
            "exp": _days_left(e.get("expiresAt")),
            # 上次用过：老库里叫 lastUsed，桌面端写 lastUsedAt，都认
            "used": (e.get("lastUsedAt") or e.get("lastUsed") or ""),
            "template": tmpl,
            "tags": [str(t) for t in (e.get("tags") or [])],
            "card": dict(card) if tmpl == "card" else {},
            "card_bank": bank,
            "card_holder": holder,
            "card_user": card_user,
            # 证件类：保留原始条目 / 解码值 / 照片，供详情卡与搜索口径用
            "entry": e if is_doc else None,
            "doc_vals": vals,
            "photos": list(e.get("photos") or []) if is_doc else [],
        })

    first_site = True
    for key in order:
        node = buckets[key]
        if node.get("doc_root"):
            node["expanded"] = True          # 证件自己就是一行，没有折叠这回事
            continue
        node["expanded"] = first_site        # 默认只展开第一组，其余折叠，一屏装得下
        first_site = False

    return [buckets[k] for k in order]
STRENGTH_SEG = {1: 3, 2: 6, 3: 9, 4: 11}

# 右键菜单：跟面板同一套深色，圆角 0（反网页那一条），选中行亮绿字
_MENU_QSS = """
QMenu { background:#1B1E23; border:1px solid #3A4048; border-radius:0; padding:5px; }
QMenu::item { padding:8px 28px 8px 18px; color:#DDE1E6; background:transparent; }
QMenu::item:selected { background:#262D35; color:#4DFFA6; }
QMenu::item:disabled { color:#6B7178; }
QMenu::separator { height:1px; background:#2E343B; margin:5px 10px; }
"""


# --------------------------------------------------------------------------
# 小工具
# --------------------------------------------------------------------------
def _ago(iso: str) -> str:
    """把 ISO 时间说成人话：刚刚 / 8 分钟前 / 3 小时前 / 2 天前。"""
    s = (iso or "").strip()
    if not s:
        return ""
    try:
        from datetime import datetime

        d = datetime.fromisoformat(s.replace(" ", "T"))
        import time as _t

        if d.tzinfo is None:
            age = _t.time() - d.timestamp()
        else:
            age = _t.time() - d.timestamp()
    except Exception:
        return ""
    if age < 0:
        return "刚刚"
    if age < 60:
        return "刚刚"
    if age < 3600:
        return f"{max(1, int(age // 60))} 分钟前"
    if age < 86400:
        return f"{int(age // 3600)} 小时前"
    if age < 86400 * 30:
        return f"{int(age // 86400)} 天前"
    return f"{int(age // (86400 * 30))} 个月前"


def _shift(c: QColor, d: int) -> QColor:
    return QColor(max(0, min(255, c.red() + d)),
                  max(0, min(255, c.green() + d)),
                  max(0, min(255, c.blue() + d)))


def _caps_font(size: int = 10, spacing: int = 2, weight: int = 400) -> QFont:
    f = font_num(size, weight)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def _caps(p: QPainter, x: int, y: int, text: str, *, size: int = 10,
          color: QColor = C_TEXT_OFF, spacing: int = 2, weight: int = 400) -> None:
    p.setFont(_caps_font(size, spacing, weight))
    p.setPen(color)
    p.drawText(x, y, text)


def _engrave(p: QPainter, rect: QRect, text: str, font: QFont,
             face: str = "#C2C8D0", edge: str = "#0A0C0F") -> None:
    """压印字：先垫一道右下暗影，再压亮面 —— 金属牌上打钢印的效果。"""
    p.setFont(font)
    fm = QFontMetrics(font)
    tw = fm.horizontalAdvance(text)
    x = rect.center().x() - tw // 2
    y = rect.center().y() + fm.ascent() // 2 - 2
    p.setPen(QColor(edge))
    p.drawText(x + 1, y + 1, text)
    p.setPen(QColor(face))
    p.drawText(x, y, text)


def _paint_strip(p: QPainter, rect: QRect, base_hex: str = "#1B1E23") -> None:
    """顶/底那条横向钢带：拉丝底 + 一道凹边，按键都长在这条带上。"""
    p.save()
    p.setClipRect(rect)
    p.drawPixmap(rect.topLeft(),
                 brushed_metal(max(1, rect.width()), max(1, rect.height()), base_hex))
    p.restore()
    paint_bevel(p, rect, raised=False, radius=0)


def _arrow(p: QPainter, c: QPoint, expanded: bool, col: QColor) -> None:
    if expanded:
        poly = QPolygon([QPoint(c.x() - 4, c.y() - 2),
                         QPoint(c.x() + 4, c.y() - 2),
                         QPoint(c.x(), c.y() + 3)])
    else:
        poly = QPolygon([QPoint(c.x() - 2, c.y() - 4),
                         QPoint(c.x() - 2, c.y() + 4),
                         QPoint(c.x() + 3, c.y())])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(col)
    p.drawPolygon(poly)


# --------------------------------------------------------------------------
# 站点铭牌：6 组低饱和暗色，按站名稳定哈希取一（灰蓝/灰绿/灰紫/灰棕/灰青/石墨）
# --------------------------------------------------------------------------
_BADGE_BASES = ("#36434F", "#30443B", "#3E394A",
                "#453D33", "#2F4244", "#34383E")


def _badge_base(name: str) -> QColor:
    h = 0
    for ch in name:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return QColor(_BADGE_BASES[h % len(_BADGE_BASES)])


def _paint_badge(p: QPainter, rect: QRect, stamp: str, base: QColor, *,
                 selected: bool = False, hovered: bool = False) -> None:
    """32px 站点铭牌：暗色底 + 内/外描边 + 右下压暗厚度，字母 800 字重。"""
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(base)
    p.drawRect(rect)
    # 右下 2px 压暗，做出厚度
    p.fillRect(QRect(rect.left(), rect.bottom() - 2, rect.width(), 2),
               QColor(0, 0, 0, 110))
    p.fillRect(QRect(rect.right() - 2, rect.top(), 2, rect.height()),
               QColor(0, 0, 0, 90))
    # 外描边：悬停 / 选中亮一档
    edge_a = 70 if (selected or hovered) else 40
    p.setPen(QPen(QColor(158, 170, 184, edge_a), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(rect.adjusted(0, 0, -1, -1))
    # 内描边高光（左上）
    p.setPen(QPen(QColor(255, 255, 255, 24), 1))
    p.drawLine(rect.left() + 1, rect.top() + 1, rect.right() - 2, rect.top() + 1)
    p.drawLine(rect.left() + 1, rect.top() + 1, rect.left() + 1, rect.bottom() - 2)
    # 字母：#E6E8EB 80% 不透明度，2 倍放大下也清晰
    face = QColor(230, 232, 235, 204)
    f = font_ui(18, 800)
    p.setFont(f)
    fm = QFontMetrics(f)
    tx = rect.center().x() - fm.horizontalAdvance(stamp) // 2
    ty = rect.center().y() + fm.ascent() // 2 - 2
    p.setPen(QColor(0, 0, 0, 140))
    p.drawText(tx + 1, ty + 1, stamp)
    p.setPen(face)
    p.drawText(tx, ty, stamp)
    p.restore()


def _draw_gear_btn(p: QPainter, r: QRect, col: QColor) -> None:
    """真齿轮：8 齿圆盘 + 中心孔（自绘，不走 ui_theme 的太阳齿）。"""
    cx, cy = r.center().x(), r.center().y()
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(QPen(col, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(col)
    for k in range(8):
        p.save()
        p.translate(cx, cy)
        p.rotate(k * 45)
        p.drawRect(QRectF(4.0, -1.2, 3.2, 2.4))
        p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPoint(cx, cy), 4.4, 4.4)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(col)
    p.drawEllipse(QPoint(cx, cy), 1.5, 1.5)
    p.restore()


def _icon(p: QPainter, kind: str, r: QRect, col: QColor, bg: QColor,
          pen_w: float = 1.8) -> None:
    """全部几何图形，没有一个 emoji。"""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(col, pen_w)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    cx, cy = r.center().x(), r.center().y()

    if kind == "lock":
        # 锁体
        body = QRect(r.left() + 3, r.top() + 8, 12, 9)
        p.drawRect(body)
        p.drawArc(r.left() + 4, r.top() + 2, 10, 12, 0, 180 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawRect(cx - 1, body.center().y() - 2, 2, 4)

    elif kind == "open":
        # 外链：方框 + 斜出右上的箭头
        p.drawRect(r.left() + 2, r.top() + 4, 11, 11)
        p.drawPolyline(QPolygon([QPoint(r.left() + 5, r.bottom() - 4),
                                 QPoint(r.right() - 4, r.top() + 5)]))
        p.drawLine(r.right() - 4, r.top() + 5, r.right() - 8, r.top() + 5)
        p.drawLine(r.right() - 4, r.top() + 5, r.right() - 4, r.top() + 9)

    elif kind == "copy":
        # 两张叠一起的板（后页右下 / 前页左上，本体约 12px）
        p.drawRect(r.left() + 6, r.top() + 5, 10, 11)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRect(r.left() + 3, r.top() + 2, 10, 11)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r.left() + 3, r.top() + 2, 10, 11)

    elif kind == "new":
        # 一根粗加号，比"方框里塞十字"在小尺寸下清楚得多
        p.drawLine(cx, r.top() + 2, cx, r.bottom() - 2)
        p.drawLine(r.left() + 2, cy, r.right() - 2, cy)

    elif kind == "hist":
        # 时钟：旧密码是按时间排的
        p.drawEllipse(QPoint(cx, cy), 7, 7)
        p.drawLine(cx, cy - 4, cx, cy + 1)
        p.drawLine(cx, cy + 1, cx + 4, cy + 3)

    elif kind == "type":
        # 键盘轮廓 + 键帽：表示"直接敲进当前输入框"
        p.drawRect(r.left() + 1, r.top() + 4, 16, 11)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawRect(r.left() + 4, r.top() + 8, 2, 2)
        p.drawRect(r.left() + 8, r.top() + 8, 2, 2)
        p.drawRect(r.left() + 12, r.top() + 8, 2, 2)
        p.drawRect(r.left() + 5, r.top() + 12, 8, 2)
    p.restore()


# --------------------------------------------------------------------------
# 列表屏
# --------------------------------------------------------------------------
class ListScreen(QWidget):
    locked = Signal()          # 顶部「锁定」键 / Esc 回到锁屏
    copy_entry = Signal(str)   # 复制某条目密码（传 entry id）
    open_site = Signal(str)    # 打开站点（传域名）
    new_item = Signal()        # 新建
    settings = Signal()        # 设置
    io_panel = Signal()        # 导入导出（Ctrl+I）
    item_edit = Signal(str)    # 编辑某条目（双击 / F2）
    item_delete = Signal(str)  # 删除某条目（Delete）
    reveal_entry = Signal(str)  # 点密码读数 → 临时显示明文（传 entry id）
    copy_account = Signal(str)  # 点账号读数 / Ctrl+Shift+C → 复制账号（传 entry id）
    copy_totp = Signal(str)    # 点验证码 → 复制六位码（传 entry id）
    copy_card = Signal(str)    # 银行卡：点「看全部」→ 二次确认后复制完整卡号（传 entry id）
    backup_now = Signal()      # Ctrl+B → 立刻存一次并留备份
    toggle_fav = Signal(str)   # Ctrl+D → 收藏/取消收藏（传 entry id）
    item_history = Signal(str)  # 详情卡「历史」→ 看这条改过的旧密码（传 entry id）
    fill_entry = Signal(str)   # 详情卡「一键填入」→ 把这条打进前台窗口（传 entry id）
    vault_rename = Signal()    # 点门板上的「某某的保险柜」→ 改名/换配色
    backer_clicked = Signal()  # 点徽章位 → 粘贴感谢码 / 看当前档位
    copy_doc = Signal(str, str)  # 证件详情卡：复制某字段（entry id, 字段 key）
    photo_open = Signal(str)   # 点证件照片缩略图（entry id）
    ocr_again = Signal(str)    # 证件「重新识别」（entry id）

    def __init__(self, parent: QWidget | None = None, *,
                 entries: list[dict] | None = None,
                 empty: bool = False, collapse_first: bool = False):
        super().__init__(parent)
        self.setFixedSize(W, H)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)
        self.setCursor(Qt.CursorShape.ArrowCursor)

        # 真库一条都没有就是空态；SITES 假数据只留给 `python screen_list.py` 单跑预览
        self._empty = empty
        if entries:
            self._sites = sites_from_entries(entries)
        else:
            self._sites = []
            self._empty = True
        if collapse_first and self._sites:
            self._sites[0]["expanded"] = False

        self._query = ""
        self._fav_only = False      # 只看收藏
        self._tag_filter: set[str] = set()   # 选中的标签筛选（可叠加收藏/搜索）
        self._search_focus = False
        self._caret_on = True
        self._hover_key = None
        self._totp_timer = QTimer(self)
        self._totp_timer.setInterval(1000)
        self._totp_timer.timeout.connect(self._tick_totp)
        self._scroll = 0.0
        self._pressed_key = None
        self._backup_text = "—"
        self._reveal_id = ""
        self._reveal_text = ""
        self._reveal_until = 0.0
        self._reveal_field = ""      # 证件详情卡：当前临时显形的字段 key
        self._list_thumbs = False    # 行上是否画照片缩略图（设置项 listThumbs）
        # 证件详情卡命中热区（每次绘制重建；_hit 里查）
        self._doc_field_hits: list = []   # (key, 值区矩形, 复制图标矩形)
        self._doc_photo_hits: list = []   # (序号, 缩略图矩形)
        self._doc_action_hits: dict = {}  # "ocr" / "edit" -> 矩形
        self._autolock_min = 5
        self._autolock_left: int | None = None   # 剩下的秒数；None = 还没解锁/不知道
        self._vault_name = ""
        self._vault_color = "green"
        self._id_rect = QRect()      # 门板上「某某的保险柜」的位置，点它改名
        self._backer = ""            # 赞助者档位（BackerLink），空 = 未点亮
        # 详情卡里的点按热区：跟着详情卡高度走（证件卡会长高，不能再用固定坐标）
        self._user_hit = QRect(USER_HIT)
        self._reveal_hit = QRect(REVEAL_HIT)
        self._totp_hit = QRect(TOTP_HIT)
        self._scroll_drag = None     # 滚动条拖动状态：(按下 y, 按下时的 _scroll)
        self._backer_rect = None     # 徽章位置；未点亮时是入口小字
        self._press_off: dict[tuple, float] = {}
        self._sel_key = None
        # 详情浮层（0.7.33）：点一下条目就在页面中间弹开，点空白/ Esc 收起。
        # 底部那条 224 高的卡留着当"随手看"，浮层才是看全的信息面板。
        self._card_open = False
        self._card_close_hit = QRect()
        self._btn = BtnLayer()          # 按钮四态与点击闸门（0.7.20）
        # BtnLayer 字符串键 → 既有元组动作（_hit / _activate 仍走元组）
        self._btn_actions = {
            "lock": ("lock",),
            "new": ("tool", 2),
            "gear": ("tool", 3),
            "expand_all": ("expand_all",),
            "card_fill": ("card_fill",),
            "open": ("tool", 0),
            "copy": ("tool", 1),
            "hist": ("hist",),
            "empty_new": ("empty_new",),
            "doc_action:edit": ("doc_action", "edit"),
            "doc_action:ocr": ("doc_action", "ocr"),
        }
        if self._sites:
            if self._sites[0]["expanded"]:
                self._sel_key = ("item", 0, 0)
            else:
                self._sel_key = ("site", 0)

        self._reb = QVariantAnimation(self)
        self._reb.setDuration(170)
        self._reb.setEasingCurve(QEasingCurve.Type.OutBack)
        self._reb.valueChanged.connect(self._on_reb)
        self._reb_key: tuple = ()

        self._caret = QTimer(self)
        self._caret.setInterval(530)
        self._caret.timeout.connect(self._tick_caret)

        # 底部轻提示（复制成功 / 已打开 / 无内容可复制）
        self._toast = ""
        self._toast_off = 0.0
        self._toast_timer = QTimer(self)
        self._toast_timer.setInterval(40)
        self._toast_timer.timeout.connect(self._tick_toast)

        self._reveal_timer = QTimer(self)
        self._reveal_timer.setInterval(400)
        self._reveal_timer.timeout.connect(self._tick_reveal)

        self.reload_prefs()

    # ---------------------------------------------------------------- 数据
    def set_entries(self, entries: list[dict]) -> None:
        """库里变了（新建/改名）之后重挂一次数据，选中落回第一条。"""
        self._sites = sites_from_entries(entries or [])
        self._empty = not self._sites
        self.hide_revealed()
        self._query = ""
        self._tag_filter = set()
        self._scroll = 0.0
        if self._sites:
            self._sel_key = (("item", 0, 0) if self._sites[0]["expanded"]
                             else ("site", 0))
        else:
            self._sel_key = None
        self._card_open = False        # 换了一套数据，浮层跟着关
        self.update()

    def show_revealed(self, entry_id: str, text: str, seconds: int = 8) -> None:
        """临时显示明文：到点自己收回去，不留状态。"""
        import time as _t

        self._reveal_id = entry_id
        self._reveal_text = text or ""
        self._reveal_until = _t.time() + max(1, int(seconds))
        self._reveal_field = ""
        self._reveal_timer.start()
        self.update()

    def reveal_doc_field(self, entry_id: str, field_key: str, text: str,
                         seconds: int = 8) -> None:
        """证件字段临时显形：复用既有 show_revealed / _revealed_now 计时机制。"""
        self._reveal_field = field_key
        self.show_revealed(entry_id, text, seconds)

    def _tick_reveal(self) -> None:
        import time as _t

        if _t.time() >= self._reveal_until:
            self._reveal_timer.stop()
            self._reveal_id = ""
            self._reveal_text = ""
            self._reveal_field = ""
        self.update()

    def hide_revealed(self) -> None:
        self._reveal_id = ""
        self._reveal_text = ""
        self._reveal_until = 0.0
        self._reveal_field = ""
        self.update()

    def is_revealed(self, entry_id: str = "") -> bool:
        """当前是否正显示明文（传 id 则只判这一条）。"""
        import time as _t

        if not self._revealed_now():
            return False
        return (not entry_id) or (self._reveal_id == entry_id)

    def _revealed_now(self) -> bool:
        import time as _t

        return bool(self._reveal_text) and _t.time() < self._reveal_until

    def reload_prefs(self) -> None:
        """设置保存后由主控回调：重读列表缩略图等本地偏好。"""
        import i18n as _i18n

        self._list_thumbs = bool(_i18n.get_pref("listThumbs", False))
        self.update()

    def _row_thumb_rect(self, row: dict) -> "QRect | None":
        """行上缩略图热区：listThumbs 开启且条目有照片时返回矩形，否则 None。"""
        if not self._list_thumbs:
            return None
        site = self._sites[row["si"]]
        item = site["items"][row["ii"]]
        if not item.get("photos"):
            return None
        r = row["rect"]
        return QRect(r.right() - 20 - doc_rows.ROW_THUMB,
                      r.center().y() - doc_rows.ROW_THUMB // 2,
                      doc_rows.ROW_THUMB, doc_rows.ROW_THUMB)

    def set_search(self, text: str) -> None:
        """外部塞一个搜索词（截图 / 自动化用），和手打效果一致。"""
        self._query = (text or "")[:24]
        self._search_focus = bool(self._query)
        self._reconcile_selection()
        self.update()

    def set_tag_filter(self, tags: list[str]) -> None:
        """外部塞标签筛选（自动化 / 测试用）。"""
        self._tag_filter = {str(t).strip() for t in (tags or []) if str(t).strip()}
        self._reconcile_selection()
        self.update()

    def set_meta(self, autolock_min: int | None = None,
                 backup_text: str | None = None) -> None:
        """底部仪表用真数据：自动锁定分钟数、上次备份。"""
        if autolock_min is not None:
            self._autolock_min = max(1, int(autolock_min))
        if backup_text is not None:
            self._backup_text = backup_text
        self.update()

    def set_autolock_left(self, seconds: int | None) -> None:
        """底部仪表那格“自动锁定”显示真倒计时（秒），None 表示先别显示读数。"""
        self._autolock_left = None if seconds is None else max(0, int(seconds))
        self.update()

    def _rows(self) -> list[dict]:
        rows: list[dict] = []
        y = ROWS_Y + 40        # 让出标签筛选排
        q = self._query.strip().lower()
        first = True
        for si, site in enumerate(self._sites):
            items = list(site["items"])
            if self._fav_only:
                items = [it for it in items if it.get("fav")]
                if not items:
                    continue
            if self._tag_filter:
                kept = [it for it in items
                        if self._tag_filter.issubset(set(it.get("tags") or []))]
                if not kept:
                    continue
                items = kept
            # 记录筛选后条目在原始 site["items"] 里的序号，供行定位
            kept_idx = [site["items"].index(it) for it in items]
            if q:
                site_hit = q in site["name"].lower() or q in site["domain"].lower()
                keep = []
                keep_idx = []
                for it, ii in zip(items, kept_idx):
                    if site_hit or self._item_matches_query(it, q):
                        keep.append(it)
                        keep_idx.append(ii)
                items = keep
                kept_idx = keep_idx
                if not items and not site_hit:
                    continue
            if not first:
                y += GROUP_GAP
            if site.get("doc_root"):
                # 证件：不画分组头，条目自己就是顶层一行
                for it, ii in zip(items, kept_idx):
                    rows.append({"key": ("item", si, ii),
                                 "kind": "item", "si": si, "ii": ii,
                                 "rect": QRect(ROWS_X, y, ROWS_W, ROW_H)})
                    y += ROW_H
                first = False
                continue
            rows.append({"key": ("site", si), "kind": "site",
                         "si": si, "ii": -1,
                         "rect": QRect(ROWS_X, y, ROWS_W, ROW_H)})
            y += ROW_H
            if site["expanded"] or q or self._tag_filter:
                for it, ii in zip(items, kept_idx):
                    rows.append({"key": ("item", si, ii),
                                 "kind": "item", "si": si, "ii": ii,
                                 "rect": QRect(ROWS_X, y, ROWS_W, ROW_H)})
                    y += ROW_H
            first = False
        return rows

    def _item_matches_query(self, it: dict, q: str) -> bool:
        """单条条目搜索命中：只碰银行名 / 持卡人 / 标签 / 备注 / 末四位。

        卡号明文、CVV 不进索引也不参与匹配；掩码末四位属于可见信息。
        证件类口径见 doc_rows.match_entry：类型名（中/英）+ 持有人 +
        号码后四位 + 标签，绝不匹配号码全文。
        """
        if doc_types.is_doc(it.get("template") or ""):
            return doc_rows.match_entry(it.get("entry") or {}, q)
        if q in it["label"].lower() or q in it.get("note", ""):
            return True
        if it.get("template") == "card":
            card = it.get("card") or {}
            hay = " ".join(str(x) for x in (card.get("bank"), card.get("holder")) if x).lower()
            if q in hay:
                return True
            tail = re.sub(r"\D", "", str(card.get("number") or ""))[-4:]
            if tail and q in tail:
                return True
        else:
            if q in it["user"].lower():
                return True
            # 附加登录方式也参与搜索：搜手机号/备用邮箱要能命中（用原文，不用掩码）
            if q and q in str(it.get("logins_q") or "").lower():
                return True
        return False

    def _entry_count(self) -> int:
        q = self._query.strip().lower()
        n = 0
        for site in self._sites:
            for it in site["items"]:
                if self._fav_only and not it.get("fav"):
                    continue
                if self._tag_filter and not self._tag_filter.issubset(set(it.get("tags") or [])):
                    continue
                if not q:
                    n += 1
                elif (q in site["name"].lower() or q in site["domain"].lower()
                      or self._item_matches_query(it, q)):
                    n += 1
        return n

    def _doc_sites(self) -> int:
        """证件自己占一行，不算「站点」；表头单独报个数。"""
        return sum(1 for s in self._sites if s.get("doc_root"))

    def _count_line(self, level: int = 0) -> str:
        """level 0 全量 / 1 紧凑 / 2 紧凑且省掉 DOCS 段（宽不够时逐级退让）。"""
        docs = self._doc_sites()
        sites = max(0, self._visible_sites() - docs)
        sp = " " if level else "  "
        if docs and level < 2:
            return f"{sites}{sp}SITES · {docs}{sp}DOCS · {self._entry_count()}{sp}ENTRIES"
        return f"{sites}{sp}SITES · {self._entry_count()}{sp}ENTRIES"

    def _visible_sites(self) -> int:
        q = self._query.strip().lower()
        if not q and not self._fav_only and not self._tag_filter:
            return len(self._sites)
        n = 0
        for site in self._sites:
            if self._fav_only and not any(it.get("fav") for it in site["items"]):
                continue
            if self._tag_filter and not any(
                    self._tag_filter.issubset(set(it.get("tags") or []))
                    for it in site["items"]):
                continue
            if (q in site["name"].lower() or q in site["domain"].lower()
                    or any(self._item_matches_query(it, q) for it in site["items"])):
                n += 1
        return n

    def _selected(self):
        k = self._sel_key
        if not k:
            return None, None
        if k[0] == "item" and k[1] < len(self._sites):
            site = self._sites[k[1]]
            if k[2] < len(site["items"]):
                return site, site["items"][k[2]]
        if k[0] == "site" and k[1] < len(self._sites):
            return self._sites[k[1]], None
        return None, None

    def select_entry(self, entry_id: str) -> bool:
        """外部（安全检查等）点名一条：选中它、必要时展开并把行滚进视口。"""
        eid = str(entry_id or "")
        if not eid:
            return False
        for si, site in enumerate(self._sites):
            for ii, it in enumerate(site["items"]):
                if str(it.get("id") or "") != eid:
                    continue
                site["expanded"] = True
                self._sel_key = ("item", si, ii)
                self._search_focus = False
                self._sync_totp_timer()
                self._ensure_visible()
                self.update()
                return True
        return False

    def _detail_rect(self) -> QRect:
        """详情卡高度按内容长：证件字段多、带照片时向上长，底边与仪表盘对齐。

        以前高度写死 224：身份证 6 个字段排到第 3 行，正好和照片缩略图、
        底部按键压在一起，看起来就是「详情被挡住」。
        """
        _site, item = self._selected()
        need = DETAIL.height()
        try:
            if item and doc_types.is_doc(item.get("template") or ""):
                specs = doc_rows.field_specs(item["template"], item.get("doc_vals") or {})
                rows = (len(specs) + 1) // 2
                ph = doc_rows.DOC_THUMB if item.get("photos") else 34
                need = 72 + rows * doc_rows.DOC_FIELD_H + 10 + ph + 16
        except Exception:
            need = DETAIL.height()
        h = min(max(DETAIL.height(), int(need)), DETAIL.height() + 150)
        return QRect(DETAIL.left(), DETAIL.bottom() - h + 1, DETAIL.width(), h)

    def _view_rect(self) -> QRect:
        """列表可视区：上沿固定，下沿跟着详情卡长高而上收。

        浮层打开时底部卡不画，列表直接铺到详情槽的下沿。
        """
        top = VIEW.top()
        bottom = DETAIL.bottom() if self._card_open else self._detail_rect().top() - 12
        return QRect(VIEW.left(), top, VIEW.width(),
                     max(140, bottom - top))

    def _overlay_rect(self) -> QRect:
        """浮层面板：横向与底部卡同宽（56..704），纵向按内容长、居中于门板。

        底部卡 224 高是硬约束，证件 6 个字段就要顶出去；浮层给到 62% 门板高，
        证件/银行卡/登录都能一次看全。
        """
        need = 470
        floor = 320
        try:
            item = self._selected()[1]
            if item and doc_types.is_doc(item.get("template") or ""):
                specs = doc_rows.field_specs(item["template"], item.get("doc_vals") or {})
                rows = (len(specs) + 1) // 2
                # 证件没有底部三键，面板只按字段+编辑键的高度走，不留死白
                extra = (10 + doc_rows.DOC_THUMB) if item.get("photos") else 0
                need = 76 + rows * doc_rows.DOC_FIELD_H + extra + 56
                floor = 240
        except Exception:
            need = 470
        h = max(floor, min(int(need), int(DOOR.height() * 0.66)))
        y = DOOR.top() + (DOOR.height() - h) // 2
        return QRect(DETAIL.left(), y, DETAIL.width(), h)

    def _card_rect(self) -> QRect:
        """当前详情卡画在哪儿：浮层开→居中面板，否则→底部槽。"""
        return self._overlay_rect() if self._card_open else self._detail_rect()

    def open_card(self) -> None:
        self._card_open = True
        self.update()

    def close_card(self) -> None:
        if not self._card_open:
            return
        self._card_open = False
        self.update()

    def _scroll_bar(self) -> QRect:
        """列表右侧那条滚动条（只在装不下时出现）。"""
        v = self._view_rect()
        return QRect(v.right() - 6, v.top() + 2, 5, max(0, v.height() - 4))

    def _card_btns(self, D: QRect | None = None):
        """底部动作键：填入 / 打开 / 复制（改了密码再多一个「历史」，四键等宽）。

        D 不传就按当前卡的位置走：浮层贴面板下沿，底部槽仍按老位置 top+174。
        """
        item = self._selected()[1]
        # 证件卡本来就没画底部三键（填入/打开/复制），浮层里更不能留三个看不见的热区
        if (self._card_open and item
                and doc_types.is_doc(item.get("template") or "")):
            return (None, None, None, None)
        n = int(item.get("hist") or 0) if item else 0
        d = D if D is not None else self._card_rect()
        top = (d.bottom() - CARD_BTN_H - 16) if self._card_open else (d.top() + 174)
        left, right = d.left() + 16, d.right() - 16
        span = right - left
        gap = 12
        if n <= 0:
            w = (span - gap * 2) // 3
            return (QRect(left, top, w, CARD_BTN_H),
                    QRect(left + (w + gap), top, w, CARD_BTN_H),
                    QRect(left + (w + gap) * 2, top, w, CARD_BTN_H),
                    None)
        w = (span - gap * 3) // 4
        return (QRect(left, top, w, CARD_BTN_H),
                QRect(left + (w + gap), top, w, CARD_BTN_H),
                QRect(left + (w + gap) * 2, top, w, CARD_BTN_H),
                QRect(left + (w + gap) * 3, top, w, CARD_BTN_H))

    def _register_buttons(self) -> None:
        """把所有键帽矩形登记进统一按钮层；能不能点由现有业务逻辑定。"""
        self._btn.clear()
        self._btn.add("lock", LOCK_BTN)
        self._btn.add("new", NEW_TOP)
        self._btn.add("gear", GEAR_TOP)
        self._btn.add("empty_new", NEW_BTN, enabled=self._empty)
        self._btn.add("expand_all", EXPAND_BTN,
                      enabled=self._expand_all_available())
        sel = self._sel_key is not None
        fl, op, cp, hs = self._card_btns()
        for k, r in (("card_fill", fl), ("open", op), ("copy", cp)):
            if r is not None:
                self._btn.add(k, r, enabled=sel)
        if hs is not None:
            self._btn.add("hist", hs, enabled=True)

    def _btn_action(self, bkey: str):
        return self._btn_actions.get(bkey)

    def _entry_id(self, key) -> str:
        """("item", i, j) / ("site", i) → 真实 entry id（演示数据没有 id 就返回空）。"""
        if not key:
            return ""
        if key[0] == "item" and key[1] < len(self._sites):
            site = self._sites[key[1]]
            if key[2] < len(site["items"]):
                return site["items"][key[2]].get("id") or ""
        elif key[0] == "site" and key[1] < len(self._sites):
            site = self._sites[key[1]]
            if site["items"]:
                return site["items"][0].get("id") or ""
        return ""

    # ---------------------------------------------------------------- 选中态
    def _reconcile_selection(self) -> None:
        """筛选或折叠以后，选中的那条可能已经不在列表里了。"""
        self._reveal_id = ""
        self._reveal_text = ""
        self._reveal_until = 0.0
        keys = [r["key"] for r in self._rows()]
        if self._sel_key in keys:
            return
        if self._sel_key and self._sel_key[0] == "item":
            parent = ("site", self._sel_key[1])
            if parent in keys:
                self._sel_key = parent
                return
        self._sel_key = keys[0] if keys else None
        if self._card_open and not self._sel_key:
            self._card_open = False        # 条目被筛没/删掉，浮层别挂着空壳

    # ---------------------------------------------------------------- 命中
    def _hit(self, pos: QPoint):
        # 浮层右下角那个 ✕：只认它自己；面板外的「点空白」在 mousePressEvent 里
        # 先收起浮层再照常处理，所以点另一行 = 一步切到那一条。
        if self._card_open and self._card_close_hit.contains(pos):
            return ("card_close",)
        if SEARCH.contains(pos):
            return ("search",)
        if LOCK_BTN.contains(pos):
            return ("lock",)
        if NEW_TOP.contains(pos):
            return ("tool", 2)
        if GEAR_TOP.contains(pos):
            return ("tool", 3)
        if self._expand_all_available() and EXPAND_BTN.contains(pos):
            return ("expand_all",)
        for t, r in self._tag_chips():
            if r.contains(pos):
                return ("tag", t)
        # 证件详情卡：字段复制 / 字段显形 / 照片 / 动作入口
        _sel_doc = self._selected()[1]
        if _sel_doc and doc_types.is_doc(_sel_doc.get("template") or ""):
            for _key, _vrect, _crect in self._doc_field_hits:
                if _crect.contains(pos):
                    return ("copy_doc", _key)
            for _key, _vrect, _crect in self._doc_field_hits:
                if _vrect.contains(pos):
                    return ("doc_reveal", _key)
            for _i, _r in self._doc_photo_hits:
                if _r.contains(pos):
                    return ("photo_open",)
            for _kind, _r in self._doc_action_hits.items():
                if _r.contains(pos):
                    return ("doc_action", _kind)
        if self._user_hit.contains(pos) and self._selected()[1] is not None:
            return ("copy_user",)
        _it = self._selected()[1]
        if self._reveal_hit.contains(pos) and _it is not None:
            # 银行卡：「看全部」走二次确认复制完整卡号；其余类型走显形
            return ("copy_card",) if _it.get("template") == "card" else ("reveal",)
        if self._totp_hit.contains(pos) and _it and _it.get("totp"):
            return ("copy_totp",)
        if self._id_rect.contains(pos):
            return ("vaultname",)
        if getattr(self, "_backer_rect", None) is not None and self._backer_rect.contains(pos):
            return ("backer",)
        fl, op, cp, hs = self._card_btns()
        if hs is not None and hs.contains(pos):
            return ("hist",)
        if cp.contains(pos):
            return ("tool", 1)
        if op.contains(pos):
            return ("tool", 0)
        if fl.contains(pos):
            return ("card_fill",)
        _v = self._view_rect()
        for row in self._rows():
            if _v.contains(pos) and row["rect"].contains(QPoint(pos.x(), pos.y() + round(self._scroll))):
                return row["key"]
        if self._empty and NEW_BTN.contains(pos):
            return ("empty_new",)
        return None

    # ---------------------------------------------------------------- 滚动
    def _max_scroll(self) -> float:
        rows = self._rows()
        if not rows:
            return 0.0
        bottom = max(r["rect"].bottom() for r in rows)
        return max(0.0, bottom + 10 - self._view_rect().bottom())

    def _ensure_visible(self) -> None:
        """方向键走位后把选中行推回视口，免得选到看不见的地方。"""
        if not self._sel_key:
            return
        _v = self._view_rect()
        for row in self._rows():
            if row["key"] == self._sel_key:
                top, bottom = row["rect"].top(), row["rect"].bottom()
                if top - round(self._scroll) < _v.top() + 4:
                    self._scroll = max(0.0, top - _v.top() - 4)
                elif bottom - round(self._scroll) > _v.bottom() - 4:
                    self._scroll = min(self._max_scroll(), bottom - _v.bottom() + 4)
                return

    def wheelEvent(self, e) -> None:
        self._scroll = max(0.0, min(self._max_scroll(),
                                     self._scroll - e.angleDelta().y() / 120 * 56))
        self.update()

    def _is_enabled(self, key) -> bool:
        if key and key[0] == "tool":
            if key[1] in (2, 3):
                return True
            return self._sel_key is not None
        if key and key[0] == "card_fill":
            return self._sel_key is not None
        return True

    # ---------------------------------------------------------------- 动画
    def _on_reb(self, v) -> None:
        self._press_off[self._reb_key] = float(v)
        self.update()

    def _release(self, key) -> None:
        self._reb.stop()
        self._reb_key = key
        self._press_off[key] = 1.0
        self._reb.setStartValue(1.0)
        self._reb.setEndValue(0.0)
        self._reb.start()

    def _tick_caret(self) -> None:
        self._caret_on = not self._caret_on
        self.update()

    def toast(self, msg: str) -> None:
        """底部弹一条 1.8 秒后自动下沉的提示。"""
        self._toast = msg
        self._toast_off = 1.0
        self._toast_timer.start()
        self.update()

    def _tick_toast(self) -> None:
        self._toast_off -= 0.055
        if self._toast_off <= 0:
            self._toast_off = 0.0
            self._toast = ""
            self._toast_timer.stop()
        self.update()

    # ---------------------------------------------------------------- 事件
    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        pos = e.position().toPoint()
        # 浮层开着：点面板外先收起（顺手继续走正常流程，点另一行就是一步切页）
        if self._card_open and not self._overlay_rect().contains(pos):
            self.close_card()
        # 滚动条：按住就能拖，先于一切热区判断
        if self._max_scroll() > 0 and self._scroll_bar().adjusted(-8, -4, 10, 4).contains(pos):
            self._scroll_drag = True
            self._scroll_to(pos.y())
            return
        # 唯一闸门：禁用的键帽在这里就被吃掉，下面的分支只有启用态能走到
        bkey = self._btn.press(pos)
        if bkey is not None:
            k = self._btn_action(bkey)
            if k is not None:
                self._pressed_key = k
                self._press_off[k] = 1.0
                self.update()
                return
        # 非按钮热区（搜索槽 / 行选择 / 读数 / 链接 / 标签）保留原 _hit 逻辑
        k = self._hit(pos)
        if k is None:
            return
        if k == ("search",):
            self._search_focus = True
            self._caret_on = True
            self._caret.start()
            self._pressed_key = k
            self._press_off[k] = 1.0
            self.update()
            return
        if not self._is_enabled(k):
            return
        self._pressed_key = k
        self._press_off[k] = 1.0
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self._scroll_drag is not None:
            self._scroll_drag = None
            self.update()
            return
        pos = e.position().toPoint()
        self._btn.release(pos)
        k = self._pressed_key
        self._pressed_key = None
        if k:
            self._release(k)
        if k and self._hit(pos) == k:
            self._activate(k)

    def mouseMoveEvent(self, e) -> None:
        pos = e.position().toPoint()
        if self._scroll_drag is not None:
            self._scroll_to(pos.y())
            return
        if self._btn.hot(pos):
            self.update()
        k = self._hit(pos)
        if k is None and self._max_scroll() > 0 and \
                self._scroll_bar().adjusted(-8, -4, 10, 4).contains(pos):
            k = ("scrollbar",)
        if k != self._hover_key:
            self._hover_key = k
            clickable = k is not None and self._is_enabled(k)
            self.setCursor(Qt.CursorShape.PointingHandCursor if clickable
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, e) -> None:
        self._btn.leave()
        self._hover_key = None
        self.update()

    # ---------------------------------------------------------------- 右键菜单
    # 菜单内容做成纯数据（_menu_spec），弹窗只是把它翻译成 QMenu：
    # 数据能测，弹窗不能（exec 会阻塞）。
    def _menu_spec(self, pos) -> tuple[str, list]:
        k = self._hit(pos)
        if k and k[0] == "item":
            self._sel_key = k
            self._sync_totp_timer()
            self.update()
            site = self._sites[k[1]]
            it = site["items"][k[2]]
            spec = [("复制密码", "Ctrl+C", "copy"),
                    ("复制账号", "Ctrl+Shift+C", "copy_user")]
            if it.get("totp"):
                spec.append(("复制验证码", "", "copy_totp"))
            spec += [None,
                     ("编辑这条", "F2", "edit"),
                     ("取消收藏" if it.get("fav") else "收藏", "Ctrl+D", "fav"),
                     None,
                     ("删除（可恢复）", "Delete", "delete")]
            return f'{site["name"]} · {it["label"]}', spec
        if k and k[0] == "site":
            site = self._sites[k[1]]
            self._sel_key = k
            self.update()
            return site["name"], [
                ("新建条目", "Ctrl+N", "new"),
                ("收起这一组" if site.get("expanded") else "展开这一组", "", "toggle"),
                None,
                ("只看收藏", "Ctrl+Shift+D", "fav_only"),
            ]
        return "密码保险柜 · 全局操作", [
            ("新建条目", "Ctrl+N", "new"),
            ("设置", "", "settings"),
            ("导入导出", "Ctrl+I", "io"),
            ("立刻备份", "Ctrl+B", "backup"),
            None,
            ("锁定", "Esc", "lock"),
        ]

    def _menu_action(self, action: str) -> None:
        site, item = self._selected()
        eid = self._entry_id(self._sel_key)
        if action == "copy" and eid:
            self.copy_entry.emit(eid)
        elif action == "copy_user" and eid:
            self._copy_account()
        elif action == "copy_totp" and item and item.get("id"):
            self.copy_totp.emit(item["id"])
        elif action == "edit" and eid:
            self.item_edit.emit(eid)
        elif action == "fav" and eid:
            self.toggle_fav.emit(eid)
        elif action == "delete" and eid:
            self.item_delete.emit(eid)
        elif action == "new":
            self.new_item.emit()
        elif action == "toggle" and self._sel_key and self._sel_key[0] == "site":
            si = self._sel_key[1]
            self._sites[si]["expanded"] = not self._sites[si]["expanded"]
            self._reconcile_selection()
            self._sync_totp_timer()
            self.update()
        elif action == "fav_only":
            self._toggle_fav_only()
        elif action == "settings":
            self.settings.emit()
        elif action == "io":
            self.io_panel.emit()
        elif action == "backup":
            self.backup_now.emit()
        elif action == "lock":
            self.locked.emit()

    def contextMenuEvent(self, e) -> None:
        from PySide6.QtGui import QKeySequence
        from PySide6.QtWidgets import QMenu

        title, rows = self._menu_spec(e.pos())
        m = QMenu(self)
        m.setStyleSheet(_MENU_QSS)
        m.setFont(font_ui(14))
        head = m.addAction(title)
        head.setEnabled(False)
        m.addSeparator()
        acts: dict = {}
        for row in rows:
            if row is None:
                m.addSeparator()
                continue
            label, sc, code = row
            a = m.addAction(label)
            if sc:
                a.setShortcut(QKeySequence(sc))
                a.setShortcutVisibleInContextMenu(True)
            acts[a] = code
        chosen = m.exec(e.globalPos())
        if chosen is not None and chosen in acts:
            self._menu_action(acts[chosen])

    def _activate(self, key) -> None:
        if not key:
            return
        if key[0] == "site":
            self._sel_key = key
            self._sites[key[1]]["expanded"] = not self._sites[key[1]]["expanded"]
            self._reconcile_selection()
            self._sync_totp_timer()
            self.update()
        elif key[0] == "item":
            self._sel_key = key
            self._sync_totp_timer()
            self.open_card()          # 点一下条目 = 详情浮层弹开（0.7.33）
            self.update()
        elif key[0] == "card_close":
            self.close_card()
        elif key[0] == "lock":
            self.locked.emit()
        elif key[0] == "vaultname":
            self.vault_rename.emit()
        elif key[0] == "backer":
            self.backer_clicked.emit()
        elif key[0] == "empty_new":
            self.new_item.emit()
        elif key[0] == "tool":
            self._tool(key[1])
        elif key[0] == "reveal":
            eid = self._entry_id(self._sel_key)
            if eid:
                self.reveal_entry.emit(eid)
        elif key[0] == "copy_user":
            self._copy_account()
        elif key[0] == "copy_totp":
            site, item = self._selected()
            if item and item.get("id"):
                self.copy_totp.emit(item["id"])
        elif key[0] == "copy_card":
            site, item = self._selected()
            if item and item.get("id"):
                self.copy_card.emit(item["id"])
        elif key[0] == "copy_doc":
            site, item = self._selected()
            if item and item.get("id"):
                self.copy_doc.emit(item["id"], key[1])
        elif key[0] == "doc_reveal":
            site, item = self._selected()
            if item and item.get("id"):
                # 再点同一个字段 = 立刻收起（跟密码显形同一套手感）
                if (self._revealed_now() and self._reveal_id == item["id"]
                        and self._reveal_field == key[1]):
                    self.hide_revealed()
                else:
                    vals = item.get("doc_vals") or {}
                    raw = str(vals.get(key[1]) or "")
                    self.reveal_doc_field(item["id"], key[1], raw)
        elif key[0] == "photo_open":
            eid = self._entry_id(self._sel_key)
            if eid:
                self.photo_open.emit(eid)
        elif key[0] == "doc_action":
            eid = self._entry_id(self._sel_key)
            if not eid:
                return
            if key[1] == "ocr":
                self.ocr_again.emit(eid)
            elif key[1] == "edit":
                self.item_edit.emit(eid)
        elif key[0] == "hist":
            site, item = self._selected()
            if item and item.get("id"):
                self.item_history.emit(item["id"])
        elif key[0] == "tag":
            self._toggle_tag(key[1])
        elif key[0] == "expand_all":
            self.toggle_all_expanded()
        elif key[0] == "card_fill":
            site, item = self._selected()
            if item is None:                       # 选中的是站点 → 填它第一条
                if site is None or not site["items"]:
                    self.toast("先选一条再填入")
                    return
                item = site["items"][0]
            if not item.get("id"):
                self.toast("这是演示数据，没有真实密码")
                return
            self.fill_entry.emit(item["id"])

    def _tool(self, i: int) -> None:
        site, item = self._selected()
        if i == 0:                                  # 打开
            if site is None or not site.get("domain"):
                self.toast("这个站点没记网址，打不开")
                return
            self.open_site.emit(site["domain"])
            self.toast(f"已在浏览器打开 {site['domain']}")
        elif i == 1:                                # 复制
            if site is None:
                self.toast("先选一条再复制")
                return
            if item is None:                        # 选中的是站点 → 复制它第一条
                if not site["items"]:
                    self.toast("这个站点里没有条目")
                    return
                item = site["items"][0]
            if not item.get("id"):
                self.toast("这是演示数据，没有真实密码")
                return
            self.copy_entry.emit(item["id"])
        elif i == 2:                                # 新建
            self.new_item.emit()
        elif i == 3:                                # 设置
            self.settings.emit()

    def _tick_totp(self) -> None:
        site, item = self._selected()
        if not (item and item.get("totp")):
            self._totp_timer.stop()
            return
        self.update(self._totp_hit.adjusted(-8, -8, 8, 8))

    def _toggle_fav_only(self) -> None:
        self._fav_only = not self._fav_only
        self._reconcile_selection()
        self.update()
        if self._fav_only:
            n = self._entry_count()
            self.toast(f"只看收藏（{n} 条）· 再按 Ctrl+Shift+D 看全部" if n
                       else "还没有收藏 · Ctrl+D 能把选中的那条收进来")
        else:
            self.toast("显示全部条目")

    def _toggle_tag(self, tag: str) -> None:
        """标签点选切换；可叠加收藏/搜索。再点一次取消该标签。"""
        if tag in self._tag_filter:
            self._tag_filter.discard(tag)
        else:
            self._tag_filter.add(tag)
        self._reconcile_selection()
        self.update()
        n = self._entry_count()
        if self._tag_filter:
            self.toast(f"标签「{tag}」筛选（{n} 条）· 再点一次取消")
        else:
            self.toast("显示全部条目")

    def _toggle_all_groups(self) -> None:
        want = not all(s["expanded"] for s in self._sites) if self._sites else True
        for s in self._sites:
            s["expanded"] = want
        self._reconcile_selection()
        self.update()
        self.toast("全部展开" if want else "全部折叠")

    def _sync_totp_timer(self) -> None:
        """选中的条目带密钥才每秒重绘一次（验证码会自己跳）。"""
        site, item = self._selected()
        want = bool(item and item.get("totp"))
        if want and not self._totp_timer.isActive():
            self._totp_timer.start(1000)
        elif not want and self._totp_timer.isActive():
            self._totp_timer.stop()

    def _copy_account(self) -> None:
        site, item = self._selected()
        if site is None:
            self.toast("先选一条再复制")
            return
        if item is None:
            if not site["items"]:
                self.toast("这个站点里没有条目")
                return
            item = site["items"][0]
        if not item.get("id"):
            self.toast("这是演示数据，没有真实账号")
            return
        if not (item.get("user") or "").strip() or item["user"].strip() == "—":
            self.toast("这条没记账号")
            return
        self.copy_account.emit(item["id"])

    def _move_sel(self, step: int) -> None:
        keys = [r["key"] for r in self._rows()]
        if not keys:
            return
        if self._sel_key in keys:
            i = keys.index(self._sel_key) + step
            i = max(0, min(len(keys) - 1, i))
        else:
            i = 0
        self._sel_key = keys[i]
        self._ensure_visible()
        self.update()

    def _expand_sel(self, on: bool) -> None:
        k = self._sel_key
        if not k:
            return
        if k[0] == "item":
            if on:
                return
            self._sel_key = ("site", k[1])
            self.update()
        else:
            self._sites[k[1]]["expanded"] = on
            self._reconcile_selection()
            self.update()

    def keyPressEvent(self, e) -> None:
        key = e.key()
        if key == Qt.Key.Key_F5:            # 浏览器刷新在这里不存在
            e.ignore()
            return
        if self._search_focus:
            if key == Qt.Key.Key_Escape:
                self._search_focus = False
                self._caret.stop()
                self._query = ""
                self._reconcile_selection()
                self.update()
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._search_focus = False
                self._caret.stop()
                self.update()
                return
            if key == Qt.Key.Key_Backspace:
                self._query = self._query[:-1]
                self._reconcile_selection()
                self.update()
                return
            t = e.text()
            if t and t.isprintable() and len(t) == 1:
                if len(self._query) < 24:
                    self._query += t
                self._reconcile_selection()
                self.update()
                return
            return

        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self._move_sel(1 if key == Qt.Key.Key_Down else -1)
        elif key == Qt.Key.Key_Right:
            self._expand_sel(True)
        elif key == Qt.Key.Key_Left:
            self._expand_sel(False)
        elif (key == Qt.Key.Key_C
              and e.modifiers() & Qt.KeyboardModifier.ControlModifier
              and e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self._copy_account()                # Ctrl+Shift+C 复制账号
        elif key == Qt.Key.Key_F and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._search_focus = True           # Ctrl+F 直接进搜索
            self._caret.start()
            self.update()
        elif key == Qt.Key.Key_C and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._tool(1)                       # Ctrl+C 复制
        elif key == Qt.Key.Key_O and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._tool(0)                       # Ctrl+O 打开
        elif key == Qt.Key.Key_N and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._tool(2)                       # Ctrl+N 新建
        elif key == Qt.Key.Key_B and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.backup_now.emit()              # Ctrl+B 立刻备份
        elif (key == Qt.Key.Key_D
              and e.modifiers() & Qt.KeyboardModifier.ControlModifier
              and e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self._toggle_fav_only()             # Ctrl+Shift+D 只看收藏
        elif key == Qt.Key.Key_E and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._toggle_all_groups()           # Ctrl+E 全展开 / 全折叠
        elif key == Qt.Key.Key_D and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            _site, _item = self._selected()     # Ctrl+D 收藏 / 取消
            if _item is not None and _item.get("id"):
                self.toggle_fav.emit(_item["id"])
        elif key == Qt.Key.Key_I and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.io_panel.emit()                # Ctrl+I 导入导出
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._sel_key and self._sel_key[0] == "site":
                self._expand_sel(not self._sites[self._sel_key[1]]["expanded"])
            else:
                self._tool(1)                   # 选中条目回车 = 复制（最常用的动作）
        elif key in (Qt.Key.Key_F2, Qt.Key.Key_Delete):
            if self._sel_key and self._sel_key[0] == "item":
                eid = self._entry_id(self._sel_key)
                if eid:
                    if key == Qt.Key.Key_Delete:
                        self.item_delete.emit(eid)
                    else:
                        self.item_edit.emit(eid)
        elif key == Qt.Key.Key_Escape:
            if self._card_open:          # 浮层先收，别一按 Esc 就把柜子锁了
                self.close_card()
            else:
                self.locked.emit()

    def mouseDoubleClickEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        hit = self._hit(e.position().toPoint())
        if hit and hit[0] == "item":
            eid = self._entry_id(hit)
            if eid:
                self.item_edit.emit(eid)

    # ---------------------------------------------------------------- 绘制
    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), C_DEEP)
        paint_vignette(p, self.rect(), strength=150)

        self._register_buttons()
        self._paint_header(p)
        self._paint_topkeys(p)
        self._paint_door(p)
        if self._card_open:
            self._paint_card_overlay(p)
        self._paint_toast(p)

        # 窗口最外圈一道深边：贴边不可能出现白线
        p.setPen(QPen(C_EDGE_LO, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))

    # ---- 顶部 ----
    def _paint_header(self, p: QPainter) -> None:
        hdr = QRect(0, 0, W, HEADER_H)
        p.fillRect(hdr, C_DEEP)
        _paint_strip(p, hdr, "#1A1D22")

        # 搜索槽（按下时槽底压暗，和别的键同一套反馈）
        soff = self._press_off.get(("search",), 0.0)
        srect = QRect(SEARCH)
        p.fillRect(srect, QColor("#0B0D10") if soff > 0.5 else QColor("#101317"))
        paint_inset(p, srect, depth=2, radius=2)

        # 放大镜
        mx, my = SEARCH.left() + 20, SEARCH.center().y() - 1
        p.setPen(QPen(C_TEXT_DIM, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPoint(mx, my), 5, 5)
        p.drawLine(mx + 4, my + 4, mx + 8, my + 8)

        # 文字 / 占位
        tx = SEARCH.left() + 40
        if self._query:
            p.setFont(font_ui(13))
            p.setPen(C_TEXT)
            p.drawText(tx, SEARCH.center().y() + 5, self._query)
            caret_x = tx + QFontMetrics(font_ui(13)).horizontalAdvance(self._query) + 2
        elif self._search_focus:
            caret_x = tx
        else:
            p.setFont(font_ui(13))
            p.setPen(C_TEXT_OFF)
            p.drawText(tx, SEARCH.center().y() + 5, "搜索站点或账号")
            caret_x = None

        if self._search_focus and self._caret_on and caret_x is not None:
            p.setPen(QPen(C_OK, 1))
            p.drawLine(caret_x, SEARCH.center().y() - 8, caret_x, SEARCH.center().y() + 8)

        # 右上角读数：只看收藏时换成琥珀色的 ★
        _n = self._entry_count()
        p.setFont(font_num(11, 700 if self._fav_only else 400))
        p.setPen(QColor("#D9A441") if self._fav_only else C_TEXT_OFF)
        _ro = f"★ {_n}" if self._fav_only else f"{_n} 条"
        p.drawText(SEARCH.adjusted(0, 0, -14, 0),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, _ro)

        # 锁定键
        # 和锁屏右上完全同款：指示灯在左，状态字在右，绿=已解锁
        paint_state_key(p, LOCK_BTN, C_GLOW, "已解锁", font_size=18)

    # ---- 库身份（谁在用这台机器） ----
    def set_vault_profile(self, name: str, color: str = "green") -> None:
        self._vault_name = str(name or "").strip()
        self._vault_color = str(color or "green")
        self.update()

    def _id_label(self) -> str:
        if not self._vault_name:
            return "我的保险柜"
        return f"『{self._vault_name}』的保险柜"

    def _id_color(self) -> QColor:
        return {"blue": QColor("#5AC8FF"),
                "yellow": QColor("#FFC94D")}.get(self._vault_color, QColor("#4DFFA6"))

    # ---- 赞助者徽章（跨端联动，和巧手同一套档位） ----
    def set_backer(self, tier: str) -> None:
        self._backer = str(tier or "")
        self.update()

    def _paint_backer(self, p: QPainter, x: int, y: int, max_right: int = 0) -> None:
        """点亮时是带档位色的徽章；未点亮只留一行很淡的入口字，不抢视线。

        max_right > 0 时宽度被截到那里，绝不压到右上角的统计数字上。
        """
        try:
            import backer_link as bl
        except Exception:
            self._backer_rect = None
            return
        on = bool(self._backer) and self._backer in bl.TIERS
        hover = self._hover_key == ("backer",)
        fm = QFontMetrics(font_ui(12, 700))
        room = (max_right - x) if max_right > 0 else 190
        if room < 40:
            self._backer_rect = None
            return
        if on:
            text = bl.chip_text(self._backer)
            hc = bl.is_high_contrast()
            color = QColor(bl.tier_color(self._backer, high_contrast=hc))
            w = fm.horizontalAdvance(text) + 20
            r = QRect(x, y, min(w, 190, room), 24)
            self._backer_rect = r
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(color, 2 if hc else 1))
            p.drawRoundedRect(r.adjusted(0, 0, -1, -1), 12, 12)
            p.setFont(_badge_font(12, 700))
            # 高对比模式：白/黑字 + 2px 描边，不只靠颜色区分档位
            p.setPen(color if not hc else QColor("#000000" if color.lightness() > 128 else "#FFFFFF"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        else:
            text = "⊕ 赞助者徽章"
            w = fm.horizontalAdvance(text) + 14
            r = QRect(x, y, min(w, 160, room), 24)
            self._backer_rect = r
            p.setFont(font_ui(12))
            p.setPen(QColor("#6E7681") if not hover else QColor("#9AA3AD"))
            p.drawText(r, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)

    # ---- 通用按键 ----
    def _paint_key(self, p: QPainter, rect: QRect, bkey: str, action, *,
                   icon: str | None = None, icon_draw=None, label: str = "",
                   font_size: int = 17, enabled: bool = True) -> None:
        import i18n as _i18n
        label = _i18n.tr(label)
        builtin = {"new", "plus", "gear", "arrow"}
        if icon and icon not in builtin and icon_draw is None:
            _kind = icon
            icon_draw = lambda pp, rr, cc, _k=_kind: _icon(
                pp, _k, rr, cc, QColor("#1B1E23"), pen_w=2.0)
        paint_btn(p, rect, label,
                  icon=icon if icon in builtin else None,
                  icon_draw=icon_draw, kind="key",
                  font=font_ui(font_size, 800),
                  state=self._btn.state(bkey, enabled=enabled),
                  sink=self._press_off.get(action, 0.0))

    # ---- 门板 ----
    def _paint_door(self, p: QPainter) -> None:
        paint_door(p, DOOR, radius=3)
        inner = DOOR.adjusted(12, 12, -12, -12)

        # 标题行要躲开门板四角的铆钉（铆钉在 inner 内 18px 处，半径 6）
        if self._backer:
            try:
                import backer_link as _bl
                _c = QColor(_bl.tier_color(self._backer, high_contrast=_bl.is_high_contrast()))
                _c.setAlpha(120)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_c, 1))
                p.drawRoundedRect(inner.adjusted(-5, -5, 5, 5), 6, 6)
            except Exception:
                pass
        _caps(p, inner.left() + 8, inner.top() + 46, "VAULT INDEX", spacing=2)

        # 谁的保险柜：发光字，点一下改名/换色
        lab = self._id_label()
        f_id = font_ui(16, 800)
        p.setFont(f_id)
        fm_id = QFontMetrics(f_id)
        caps_w = QFontMetrics(_caps_font(10)).horizontalAdvance("VAULT INDEX") + 22
        id_x = inner.left() + 8 + caps_w
        # 右上角统计先量好：名字、徽章都得在它左边站住，不能被它压
        _fm_c = QFontMetrics(_caps_font(10))
        _avail = inner.right() - 44 - id_x
        _cnt = self._count_line(0)
        _need = _fm_c.horizontalAdvance(_cnt)
        for _lv in (1, 2):
            if _need <= _avail - 140 - 8 - 190 - 12:
                break
            _cnt = self._count_line(_lv)
            _need = _fm_c.horizontalAdvance(_cnt)
        p.setFont(_caps_font(10))
        p.setPen(C_TEXT_OFF)
        p.drawText(QRect(inner.left(), inner.top() + 34, inner.width() - 44, 18),
                   Qt.AlignmentFlag.AlignRight, _cnt)
        cnt_left = inner.right() - 44 - _need
        # 布局从右往左定：统计贴右（位置固定），徽章紧贴统计左边，名字截到徽章左边。
        # 以前徽章直接跟在名字后面，名字一长就压到统计上，看起来像被挡住。
        _bk_x = 0
        _bk_w = 0
        try:
            import backer_link as _blm

            _bk_txt = (_blm.chip_text(self._backer)
                       if (self._backer and self._backer in _blm.TIERS) else "⊕ 赞助者徽章")
            _bk_w = min(190, QFontMetrics(font_ui(12, 700)).horizontalAdvance(_bk_txt) + 22)
        except Exception:
            _bk_w = 0
        name_min = 140
        if _bk_w:
            _cand = cnt_left - 20 - _bk_w
            if _cand - 12 - id_x >= name_min:
                _bk_x = _cand
            else:
                _bk_w = 0
        id_max = (_bk_x - 12 - id_x) if _bk_x else (cnt_left - 20 - id_x)
        id_max = max(60, id_max)
        lab = fm_id.elidedText(lab, Qt.TextElideMode.ElideRight, max(40, id_max - 18))
        id_w = min(fm_id.horizontalAdvance(lab) + 18, id_max)
        self._id_rect = QRect(id_x, inner.top() + 30, max(60, id_w), 24)
        col = self._id_color()
        halo = QColor(col)
        halo.setAlpha(42)
        p.setFont(f_id)
        p.setPen(halo)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            p.drawText(self._id_rect.translated(dx, dy),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lab)
        p.setPen(col)
        p.drawText(self._id_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   lab)
        if self._hover_key == ("vaultname",):
            p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 140), 1))
            p.drawLine(self._id_rect.left(), self._id_rect.bottom() - 2,
                       self._id_rect.left() + fm_id.horizontalAdvance(lab),
                       self._id_rect.bottom() - 2)

        if _bk_x:
            self._paint_backer(p, _bk_x, self._id_rect.top(), max_right=cnt_left - 16)
        else:
            self._backer_rect = None

        rule_y = inner.top() + 58
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(inner.left(), rule_y, inner.right(), rule_y)
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(inner.left(), rule_y + 1, inner.right(), rule_y + 1)

        if self._sites:
            self._paint_tag_filter(p)
            self._paint_expand_all(p)
            self._paint_rows(p)
            if not self._card_open:
                self._paint_detail(p)
            self._paint_gauges(p)
        else:
            self._paint_empty(p)

        # 门板下沿刻字（左侧避开门轴铆钉）
        p.setFont(font_num(10))
        p.setPen(C_TEXT_OFF)
        p.drawText(DOOR.left() + 44, DOOR.bottom() - 30,
                   "SN  PWM-0001  ·  MADE FOR LOCAL USE ONLY")
        p.drawText(QRect(DOOR.left(), DOOR.bottom() - 46, DOOR.width() - 40, 20),
                   Qt.AlignmentFlag.AlignRight, VERSION_TEXT)

    def _paint_card_overlay(self, p: QPainter) -> None:
        """详情浮层：压暗底图 + 居中面板，点空白处收起。

        画的是同一套详情（_paint_detail），只是换了一块更大的矩形：卡里的热区、
        读数、动作键全部按 D 现算，所以复制/显形/填入照旧能点。
        """
        D = self._overlay_rect()
        p.fillRect(DOOR.adjusted(1, 1, -1, -1), QColor(4, 6, 8, 190))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 130))
        p.drawRoundedRect(D.adjusted(-12, -10, 12, 16), 6, 6)
        p.setBrush(Qt.BrushStyle.NoBrush)
        paint_panel(p, D, radius=4, base_hex="#1B1E23", inset=True)

        self._paint_detail(p, D)

        # 右上角：✕ 关闭 + 「点空白处关闭 · Esc」提示（顶掉底部卡上的「可编辑 · F2」）
        self._card_close_hit = QRect(D.right() - 40, D.top() + 8, 26, 26)
        if self._hover_key == ("card_close",):
            p.fillRect(self._card_close_hit.adjusted(-1, -1, 1, 1), QColor("#262D35"))
        p.setFont(font_num(10))
        p.setPen(C_TEXT_OFF)
        p.drawText(QRect(D.left(), D.top() + 10, D.width() - 56, 18),
                   Qt.AlignmentFlag.AlignRight, "点空白处关闭  ·  Esc")
        c = self._card_close_hit
        p.setPen(QPen(C_TEXT_DIM, 1.6))
        p.drawLine(c.center().x() - 6, c.center().y() - 6,
                   c.center().x() + 6, c.center().y() + 6)
        p.drawLine(c.center().x() - 6, c.center().y() + 6,
                   c.center().x() + 6, c.center().y() - 6)

    # ---- 标签筛选排：只画库里实际出现过的标签，可与收藏/搜索叠加 ----
    def _all_tags(self) -> list[str]:
        seen: list[str] = []
        for site in self._sites:
            for it in site["items"]:
                for t in (it.get("tags") or []):
                    t = str(t).strip()
                    if t and t not in seen:
                        seen.append(t)
        return seen

    def _tag_chips(self) -> list[tuple[str, QRect]]:
        tags = self._all_tags()
        if not tags:
            return []
        h = 28
        gap = 10
        x = ROWS_X
        y = ROWS_Y
        chips: list[tuple[str, QRect]] = []
        for t in tags:
            fm = QFontMetrics(font_ui(13, 600))
            w = fm.horizontalAdvance(t) + 26
            if x + w > ROWS_X + ROWS_W:
                break       # 不换行，超出的标签不在第一排显示，避免越界/滚动
            chips.append((t, QRect(x, y, w, h)))
            x += w + gap
        return chips

    def _paint_tag_filter(self, p: QPainter) -> None:
        chips = self._tag_chips()
        if not chips:
            return
        for t, r in chips:
            on = t in self._tag_filter
            hover = self._hover_key == ("tag", t)
            if on:
                # 激活态：绿描边 + 约 6% 绿底
                p.fillRect(r, QColor(77, 255, 166, 15))
                p.setPen(QPen(C_GLOW, 1))
            else:
                p.setPen(QPen(QColor(158, 170, 184, 40), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(0, 0, -1, -1), 3, 3)
            p.setFont(font_ui(13, 700 if on else 400))
            p.setPen(C_GLOW if on else C_TEXT_DIM)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, t)

    # ---- 一键展开/收起：站点分组全开或全关 ----
    def _foldable_sites(self) -> list[dict]:
        return [s for s in self._sites if not s.get("doc_root")]

    def _expand_all_available(self) -> bool:
        return len(self._foldable_sites()) > 0

    def _any_folded(self) -> bool:
        return any(not s["expanded"] for s in self._foldable_sites())

    def toggle_all_expanded(self) -> None:
        sites = self._foldable_sites()
        if not sites:
            return
        target = self._any_folded()        # 有折叠的 → 全开；全开着 → 全关
        for s in sites:
            s["expanded"] = target
        self._reconcile_selection()
        self._sync_totp_timer()
        self.toast("已展开全部站点" if target else "已收起全部站点")
        self.update()

    def _paint_expand_all(self, p: QPainter) -> None:
        if not self._expand_all_available():
            return
        r = QRect(EXPAND_BTN)
        tip = "全部展开" if self._any_folded() else "全部收起"
        arrow = "▾" if self._any_folded() else "▴"
        paint_btn(p, r, f"{arrow} {tip}", font=font_ui(12, 600), radius=2,
                  state=self._btn.state("expand_all"))

    def _paint_rows(self, p: QPainter) -> None:
        rows = self._rows()
        _v = self._view_rect()
        if not rows:
            q = self._query.strip()
            cy = _v.center().y()
            p.setFont(font_ui(15, 800))
            p.setPen(C_TEXT_DIM)
            if q:
                head = f"没有匹配「{q}」的条目"
            elif self._fav_only:
                head = "还没有收藏"
            else:
                head = "没有匹配的条目"
            p.drawText(QRect(ROWS_X, cy - 34, ROWS_W, 30),
                       Qt.AlignmentFlag.AlignCenter, head)
            p.setFont(font_ui(12))
            p.setPen(C_TEXT_OFF)
            if q:
                hint = "Esc 清空搜索" if self._search_focus else "点搜索框改词，或 Esc 回锁屏"
            elif self._fav_only:
                hint = "选中一条按 Ctrl+D 收进来 · Ctrl+Shift+D 看全部"
            else:
                hint = ""
            if hint:
                p.drawText(QRect(ROWS_X, cy + 2, ROWS_W, 22),
                           Qt.AlignmentFlag.AlignCenter, hint)
            return

        p.save()
        p.setClipRect(_v)                 # 不裁的话长列表会从详情卡底下钻出来
        p.translate(0, -round(self._scroll))

        # 内凹托盘：比门板暗，四周内阴影 + 右下反光，底部 28px 渐隐回门板色
        tray = _v
        p.fillRect(tray, QColor("#15181C"))
        tray_path = QPainterPath()
        tray_path.addRoundedRect(tray.adjusted(0, 0, -1, -1), 3, 3)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawPath(tray_path)
        p.setPen(QPen(QColor(126, 138, 152, 105), 1))
        p.drawLine(tray.left() + 3, tray.bottom() - 1, tray.right() - 3, tray.bottom() - 1)
        p.drawLine(tray.right() - 1, tray.top() + 3, tray.right() - 1, tray.bottom() - 3)
        fade_h = 28
        fade = QLinearGradient(0, tray.bottom() - fade_h, 0, tray.bottom())
        fade.setColorAt(0.0, QColor("#15181C"))
        fade.setColorAt(1.0, QColor("#1B1E23"))
        p.save()
        p.setClipRect(tray)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(fade))
        p.drawRect(QRect(tray.left(), tray.bottom() - fade_h, tray.width(), fade_h))
        p.restore()

        # 组与组之间一道凹槽（不是表格线）
        prev = None
        for row in rows:
            if row["kind"] == "site" and prev is not None:
                y = row["rect"].top() - GROUP_GAP // 2
                p.setPen(QPen(C_EDGE_LO, 1))
                p.drawLine(ROWS_X + 16, y, ROWS_X + ROWS_W - 16, y)
                p.setPen(QPen(QColor("#34393F"), 1))
                p.drawLine(ROWS_X + 16, y + 1, ROWS_X + ROWS_W - 16, y + 1)
            if row["kind"] == "site":
                prev = row

        for row in rows:
            self._paint_row(p, row)

        # 站内连线：中性灰细枝，不与左侧选中绿竖条抢视线
        groups: dict[int, list[dict]] = {}
        for row in rows:
            groups.setdefault(row["si"], []).append(row)
        for _si, grp in groups.items():
            if len(grp) <= 1:
                continue
            x = ROWS_X + 32
            top = grp[0]["rect"].center().y() + 20
            bottom = grp[-1]["rect"].center().y()
            p.setPen(QPen(QColor("#3A414A"), 1))
            p.drawLine(x, top, x, bottom)
            for row in grp[1:]:
                cy = row["rect"].center().y()
                p.drawLine(x, cy, x + 28, cy)

        # 视口上下沿各一道渐隐边：滚出界的行不是硬切
        p.restore()
        edge_h = 14
        for i in range(edge_h):
            a = int(150 * (1 - i / edge_h))
            p.setPen(QColor(11, 13, 16, a))
            p.drawLine(_v.left(), _v.top() + i, _v.right(), _v.top() + i)
            p.setPen(QColor(11, 13, 16, a))
            p.drawLine(_v.left(), _v.bottom() - i, _v.right(), _v.bottom() - i)

        # 右侧滚动条：以前只吃滚轮，看不见也没法拖，长列表就像卡住了
        self._paint_scrollbar(p, _v)

    def _paint_scrollbar(self, p: QPainter, v: QRect) -> None:
        bar = self._scroll_bar()
        if self._max_scroll() <= 0 or bar.height() <= 20:
            return
        rows = self._rows()
        content = max(r["rect"].bottom() for r in rows) + 10 - v.top()
        if content <= 0:
            return
        frac = max(0.08, min(1.0, v.height() / content))
        th = max(28, int(bar.height() * frac))
        span = bar.height() - th
        pos = 0.0 if self._max_scroll() <= 0 else self._scroll / self._max_scroll()
        ty = bar.top() + int(span * max(0.0, min(1.0, pos)))
        # 槽
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 16))
        p.drawRoundedRect(bar, 2, 2)
        # 滑块：悬停/拖动时点亮成通行绿
        hot = self._hover_key == ("scrollbar",) or self._scroll_drag is not None
        p.setBrush(QColor(77, 255, 166, 200 if hot else 110))
        p.drawRoundedRect(QRect(bar.left(), ty, bar.width(), th), 2, 2)
        p.setBrush(Qt.BrushStyle.NoBrush)

    def _scroll_to(self, y: int, bar: QRect = None) -> None:
        """把滑块中心挪到 y（拖动滚动条用）。"""
        bar = bar or self._scroll_bar()
        th_frac = 1.0
        rows = self._rows()
        v = self._view_rect()
        if rows:
            content = max(r["rect"].bottom() for r in rows) + 10 - v.top()
            if content > 0:
                th_frac = max(0.08, min(1.0, v.height() / content))
        th = max(28, int(bar.height() * th_frac))
        span = max(1, bar.height() - th)
        pos = (y - bar.top() - th / 2) / span
        self._scroll = max(0.0, min(1.0, pos)) * self._max_scroll()
        self.update()

    def _paint_row(self, p: QPainter, row: dict) -> None:
        key = row["key"]
        off = self._press_off.get(key, 0.0)
        pressed = off > 0.5
        hovered = self._hover_key == key
        selected = key == self._sel_key

        r = QRect(row["rect"]).translated(0, round(off))
        if selected:
            p.fillRect(r, QColor("#16191E"))
            paint_inset(p, r, depth=2, radius=2)
        elif hovered:
            p.fillRect(r, QColor(255, 255, 255, 7))
        if selected:
            paint_glow_line(p, r.left() + 3, r.top() + 7, r.left() + 3,
                            r.bottom() - 7, C_GLOW, width=3, spread=9)

        dark = -10 if pressed else 0
        if row["kind"] == "site":
            self._paint_site_row(p, r, row, selected, hovered, dark)
        else:
            self._paint_item_row(p, r, row, selected, dark)

    def _paint_site_row(self, p: QPainter, r: QRect, row: dict,
                        selected: bool, hovered: bool, dark: int) -> None:
        site = self._sites[row["si"]]

        # 站点铭牌：暗色底按站名哈希取色，字母 800 字重
        sr = QRect(r.left() + 16, r.center().y() - 16, 32, 32)
        _paint_badge(p, sr, site["stamp"], _badge_base(site["name"]),
                     selected=selected, hovered=hovered)

        x = r.left() + 60
        # 站点名走阶梯第 3 级（强调），和下面的 15 级域名拉开一档，
        # 否则标题 17 / 副行 15 只差 2px，读着分不出主次。
        f = font_ui(L_EMPH, 700)
        p.setFont(f)
        _draw_hit(p, x, r.top() + 27, site["name"], self._query.strip().lower(),
                  C_TEXT if selected else _shift(QColor("#DEE1E5"), dark))

        p.setFont(font_num(L_AUX))
        p.setPen(QColor("#A8AEB6") if selected else C_TEXT_DIM)
        # 一组里多个账号才值得写数量；只有一条时这行只留域名，省得满屏废话
        _n = len(site["items"])
        p.drawText(x, r.top() + 45,
                   site["domain"] + (f"  ·  {_n} 个账号" if _n > 1 else ""))

        # 折叠着也看得出这组里有收藏：箭头左边挂一颗星
        if any(it.get("fav") for it in site["items"]):
            p.setFont(font_ui(12, 700))
            p.setPen(QColor("#D9A441"))
            p.drawText(QRect(r.right() - 50, r.top(), 16, r.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "★")

        # 搜索时子项是被搜索顶着展开的，箭头也得跟着朝下，别自相矛盾
        _arrow(p, QPoint(r.right() - 26, r.center().y()),
               bool(site["expanded"] or self._query.strip()),
               C_TEXT_DIM if (selected or hovered) else C_TEXT_OFF)

    def _paint_card_icon(self, p: QPainter, cx: int, cy: int, item: dict) -> None:
        """自绘银行卡小牌：圆角矩形 + 磁条 + 末四位，不用 emoji。

        0.7.19：字号下限是 15，牌面跟着放大到 46×34，末四位单独占 16 高的一行，
        不再把 15px 的字塞进 10px 的槽里裁掉上下缘。
        """
        w, h = 46, 34
        r = QRect(cx - w // 2, cy - h // 2, w, h)
        p.setPen(QPen(QColor("#3A414A"), 1))
        p.setBrush(QColor("#262B31"))
        p.drawRoundedRect(r, 3, 3)
        # 磁条
        p.fillRect(QRect(r.left() + 2, r.top() + 4, r.width() - 4, 4), QColor("#39414A"))
        # 末四位
        tail = re.sub(r"\D", "", str((item.get("card") or {}).get("number") or ""))[-4:]
        p.setFont(font_num(15, 600))
        p.setPen(C_TEXT_DIM)
        if tail:
            p.drawText(QRect(r.left() + 3, r.bottom() - 18, r.width() - 6, 16),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, tail)

    def _paint_doc_row(self, p: QPainter, r: QRect, row: dict, item: dict,
                       selected: bool, dark: int) -> None:
        """证件类行：左侧类型徽标，主行标题，第二行持有人 · 掩码号码，右侧到期 / 缩略图。"""
        t = item["template"]
        # 34×34 圆角徽标：压类型简称（中文前 2 字 / 英文首字母缩写）
        br = QRect(r.left() + 16, r.center().y() - doc_rows.BADGE_SIZE // 2,
                   doc_rows.BADGE_SIZE, doc_rows.BADGE_SIZE)
        grad = QLinearGradient(br.topLeft(), br.bottomRight())
        if selected:
            grad.setColorAt(0.0, QColor("#343A42"))
            grad.setColorAt(1.0, QColor("#262B31"))
        else:
            grad.setColorAt(0.0, QColor("#434A53"))
            grad.setColorAt(1.0, QColor("#282D34"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(br, 5, 5)
        paint_bevel(p, br, raised=True, width=1, radius=1)
        _badge = doc_rows.badge_text(t)
        if len(_badge) >= 2:
            # 2 字简称在 34px 牌里偏挤：降到 12px
            _bf = font_ui(12, 600)
        else:
            _bf = font_ui(15, 700)
        _engrave(p, br, _badge, _bf)

        x = r.left() + 62
        _q = self._query.strip().lower()
        p.setFont(font_ui(17, 600))
        _draw_hit(p, x, r.top() + 27, item["label"], _q,
                  C_TEXT if selected else _shift(QColor("#DDE1E6"), dark))
        p.setFont(font_num(14))
        _draw_hit(p, x, r.top() + 46, item["user"], _q,
                  QColor("#A8AEB6") if selected else C_TEXT_DIM)

        # 右侧：照片缩略图（listThumbs 开启）→ 到期牌 → 收藏星
        cursor = r.right() - 20
        if self._list_thumbs and item.get("photos"):
            pm = photos.thumbnail(item["photos"][0], 80)
            tr = QRect(cursor - doc_rows.ROW_THUMB,
                       r.center().y() - doc_rows.ROW_THUMB // 2,
                       doc_rows.ROW_THUMB, doc_rows.ROW_THUMB)
            paint_panel(p, tr, radius=3, base_hex="#1B1E23", inset=True)
            if pm is not None and not pm.isNull():
                inner = tr.adjusted(3, 3, -3, -3)
                scaled = pm.scaled(inner.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
                p.drawPixmap(inner.left() + (inner.width() - scaled.width()) // 2,
                             inner.top() + (inner.height() - scaled.height()) // 2, scaled)
            cursor -= doc_rows.ROW_THUMB + 10

        _exp = item.get("exp")
        if _exp_urgent(_exp):
            _txt, _lvl = _exp_label(_exp, short=True)
            _ec = C_DANGER if _lvl == "expired" else C_WARN
            _br = QRect(cursor - 58, r.center().y() - 10, 58, 20)
            p.fillRect(_br, QColor(30, 12, 10) if _lvl == "expired" else QColor(34, 26, 12))
            p.setPen(QPen(QColor(_ec.red(), _ec.green(), _ec.blue(), 110), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(_br)
            p.setFont(font_ui(11, 700))
            p.setPen(_ec)
            p.drawText(_br, Qt.AlignmentFlag.AlignCenter, _txt)
            cursor -= 64
        if item.get("fav"):
            cursor -= 20
            p.setFont(font_ui(12, 700))
            p.setPen(QColor("#D9A441"))
            p.drawText(QRect(cursor, r.top(), 16, r.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "★")

    def _paint_item_row(self, p: QPainter, r: QRect, row: dict,
                        selected: bool, dark: int) -> None:
        site = self._sites[row["si"]]
        item = site["items"][row["ii"]]
        if doc_types.is_doc(item.get("template") or ""):
            self._paint_doc_row(p, r, row, item, selected, dark)
            return
        x = r.left() + 76          # 比站点行再进 16px，层级一眼能看出来
        # 银行卡条目在左侧画一张自绘小卡（禁用 emoji）
        if item.get("template") == "card":
            self._paint_card_icon(p, r.left() + 16, r.center().y(), item)

        # 子项放大一号；颜色保持中性，绿色只留给那条分支线
        p.setFont(font_ui(17, 600))
        _q = self._query.strip().lower()
        _draw_hit(p, x, r.top() + 27, item["label"], _q,
                  C_TEXT if selected else _shift(QColor("#DDE1E6"), dark))

        p.setFont(font_num(14))
        # 银行卡：副标题挂银行名（+ 持卡人），默认掩码卡号在主账号槽
        sub = item.get("card_user") or item["user"] if item.get("template") == "card" else item["user"]
        _draw_hit(p, x, r.top() + 46, sub, _q,
                  QColor("#A8AEB6") if selected else C_TEXT_DIM)

        # 附加登录方式（邮箱/手机/用户名）：接在主账号后面，掩码显示；
        # 放不下就省略，宁可省字也不压右边的密码点串。
        _lg = item.get("logins") or []
        if _lg:
            _subw = QFontMetrics(font_num(14)).horizontalAdvance(sub)
            _avail = r.right() - 150 - (x + _subw + 12)
            if _avail > 70:
                _tail = "另有 " + " / ".join(f"{l['kind']} {l['value']}" for l in _lg)
                p.setFont(font_px(12, 500))
                p.setPen(QColor("#93A6B6") if selected else QColor("#7F8891"))
                _fm = QFontMetrics(p.font())
                p.drawText(x + _subw + 10, r.top() + 46,
                           _fm.elidedText(_tail, Qt.TextElideMode.ElideRight, _avail))

        if item.get("template") == "note":
            # 安全笔记没有密码：右侧不画密码点串 / 强度条
            dots = ""
        else:
            dots = "•" * min(item["len"], 14)
        p.setFont(font_num(13))
        p.setPen(QColor("#8A9199"))
        p.drawText(QRect(r.left(), r.top(), r.width() - 20, r.height()),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, dots)
        # 带两步验证的条目点串前挂一枚 2FA 小牌：一眼知道这条能取码
        _dw = QFontMetrics(font_num(13)).horizontalAdvance(dots)
        _cursor = r.right() - 20 - _dw - 8
        # 到期牌排在点串左边第一格：这是"要动手"的信号，比收藏星和 2FA 更该先看见
        _exp = item.get("exp")
        if _exp_urgent(_exp):
            _txt, _lvl = _exp_label(_exp, short=True)
            _ec = C_DANGER if _lvl == "expired" else C_WARN
            _br = QRect(_cursor - 58, r.center().y() - 10, 58, 20)
            p.fillRect(_br, QColor(30, 12, 10) if _lvl == "expired" else QColor(34, 26, 12))
            p.setPen(QPen(QColor(_ec.red(), _ec.green(), _ec.blue(), 110), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(_br)
            p.setFont(font_ui(11, 700))
            p.setPen(_ec)
            p.drawText(_br, Qt.AlignmentFlag.AlignCenter, _txt)
            _cursor -= 64
        if item.get("fav"):
            _cursor -= 20
            p.setFont(font_ui(12, 700))
            p.setPen(QColor("#D9A441"))
            p.drawText(QRect(_cursor, r.top(), 16, r.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "★")
        if item.get("totp"):
            br = QRect(_cursor - 34, r.center().y() - 9, 34, 18)
            p.fillRect(br, QColor(18, 38, 30))
            p.setPen(QPen(QColor(77, 255, 166, 100), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(br)
            p.setFont(font_num(10, 700))
            p.setPen(C_GLOW)
            p.drawText(br, Qt.AlignmentFlag.AlignCenter, "2FA")

    def _paint_detail(self, p: QPainter, D: QRect | None = None) -> None:
        D = D if D is not None else self._detail_rect()
        paint_panel(p, D, radius=3, base_hex="#1B1E23", inset=True)
        # 每次绘制先清旧热区，避免上一条证件的矩形残留命中
        self._doc_field_hits = []
        self._doc_photo_hits = []
        self._doc_action_hits = {}
        # 这三个热区跟着卡片走：证件卡会长高，写死坐标会点到别的地方
        self._user_hit = QRect(D.left() + 104, D.top() + 70, 300, 28)
        self._reveal_hit = QRect(D.left() + 154, D.top() + 100, 250, 30)
        self._totp_hit = QRect(D.right() - 226, D.top() + 28, 210, 32)

        x0 = D.left() + 16
        top = D.top()
        _caps(p, x0, top + 20, "SELECTED", spacing=2)
        p.setFont(_caps_font(10))
        _sel_site, _sel_item = self._selected()
        _sel_exp = _sel_item.get("exp") if _sel_item else None
        if _exp_urgent(_sel_exp):
            # 右上角原本是装饰性的 "READ ONLY · S0"，到期时直接顶掉它
            _et, _elv = _exp_label(_sel_exp, long=True)
            _ec = C_DANGER if _elv == "expired" else C_WARN
            p.setFont(font_ui(12, 700))
            p.setPen(_ec)
            p.drawText(QRect(D.left(), top + 8, D.width() - 32, 18),
                       Qt.AlignmentFlag.AlignRight, _et)
        else:
            p.setPen(C_TEXT_OFF)
            if not self._card_open:      # 浮层右上角让给 ✕ 与「点空白处关闭」
                p.drawText(QRect(D.left(), top + 8, D.width() - 32, 18),
                           Qt.AlignmentFlag.AlignRight, "可编辑 · F2")

        site, item = self._selected()
        if site is None:
            p.setFont(font_ui(14))
            p.setPen(C_TEXT_OFF)
            p.drawText(QRect(x0, top + 40, D.width() - 32, 24),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       "未选中条目")
            return

        if item and doc_types.is_doc(item.get("template") or ""):
            self._paint_doc_detail(p, D, site, item)
            return

        f = font_ui(20, 700)
        p.setFont(f)
        p.setPen(C_TEXT)
        p.drawText(x0, top + 56, site["name"])
        fw = QFontMetrics(f).horizontalAdvance(site["name"])
        p.setFont(font_ui(13))
        p.setPen(C_TEXT_DIM)
        p.drawText(x0 + fw + 10, top + 56,
                   "·  " + (item["label"] if item else "站点"))

        # 右上角：条目的两步验证码（点一下复制；剩 5 秒内转琥珀，提醒手快点）
        if item and item.get("totp"):
            try:
                from totp import now_code, spaced

                _code, _left = now_code(item["totp"])
            except Exception:
                _code, _left = "", 0
            if _code:
                _txt = spaced(_code)
                _fm = QFontMetrics(font_num(20, 700))
                _w = _fm.horizontalAdvance(_txt)
                _hot = _left <= 5
                p.setFont(font_num(20, 700))
                p.setPen(C_WARN if _hot else C_GLOW)
                _TH = self._totp_hit
                p.drawText(_TH, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                           _txt)
                p.setFont(font_num(11))
                p.setPen(C_TEXT_OFF)
                p.drawText(QRect(_TH.left(), _TH.top(),
                                 _TH.width() - _w - 10, _TH.height()),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                           f"{_left}s")
                # 码下面一条 30 秒走完的进度线：一眼知道还剩多少，比写小字干净
                _bx = _TH.right() - _w
                _bw = max(2, int(_w * _left / 30.0))
                p.fillRect(QRect(_bx, _TH.bottom() - 6, _w, 2), QColor("#22262C"))
                p.fillRect(QRect(_bx, _TH.bottom() - 6, _bw, 2),
                           C_WARN if _hot else C_GLOW)

        # 两列仪器读数：左列账号密码，右列强度与时间（右列贴面板右缘）
        lx, vx = x0, x0 + 104
        wx = D.right() - 16 - 34 - 12 * 12
        rx = wx - 104
        y1, y2 = top + 88, top + 116
        tmpl = item.get("template") if item else "login"

        # 后缀（点一下复制 / 剩余秒数 / N 位）单独占右侧一列：0.7.19 字号统一到 15 后，
        # 再让它跟主值抢宽度就会被吞成空串，用户看不到"能复制/能显形"的提示。
        SUF_W = 104
        suf_right = rx - 16            # 后缀右缘与右列标签硬留 ≥16px
        suf_x = rx - SUF_W
        val_avail = max(24, suf_x - vx - 10)

        # 左右列之间的 1px 竖直分隔线
        p.setPen(QPen(QColor("#2A2F36"), 1))
        p.drawLine(rx - 8, y1 - 10, rx - 8, y1 + 10)
        p.drawLine(rx - 8, y2 - 10, rx - 8, y2 + 10)

        if tmpl == "card":
            # 银行卡详情：银行 / 持卡人 / 有效期 / 掩码卡号，CVV 始终掩码
            card = item.get("card") or {}
            _caps(p, lx, y1, "BANK", size=9, spacing=1)
            p.setFont(font_num(13))
            p.setPen(C_TEXT)
            p.drawText(vx, y1, str(card.get("bank") or "—"))
            _caps(p, lx, y2, "CARD NO", size=9, spacing=1)
            p.setFont(font_num(13))
            p.setPen(C_TEXT)
            p.drawText(vx, y2, mask_card_number(card.get("number")) or "—")
            # 右列：持卡人 + 有效期（CVV 只显示掩码，不参与复制明文）
            _caps(p, rx, y1, "HOLDER", size=9, spacing=1)
            p.setFont(font_num(13))
            p.setPen(C_TEXT_DIM)
            p.drawText(wx, y1, str(card.get("holder") or "—"))
            _caps(p, rx, y2, "VALID", size=9, spacing=1)
            p.setFont(font_num(13))
            p.setPen(C_TEXT_DIM)
            p.drawText(wx, y2, str(card.get("exp") or "—"))
        else:
            _fm_v = QFontMetrics(font_num(L_BODY))
            _fm_s = QFontMetrics(font_num(L_AUX))

            def _val(y: int, text: str, color) -> None:
                """主值统一截断到后缀列左边，绝不越界去挤后缀。"""
                p.setFont(font_num(L_BODY))
                p.setPen(color)
                p.drawText(vx, y, _fm_v.elidedText(text, Qt.TextElideMode.ElideRight,
                                                  val_avail))

            def _suf(y: int, text: str) -> None:
                if not text:
                    return
                p.setFont(font_num(L_AUX))
                p.setPen(C_TEXT_OFF)
                # 后缀列右对齐收口，右缘距右列标签 ≥16px
                p.drawText(QRect(suf_right - SUF_W, y - 14, SUF_W, 22),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                           _fm_s.elidedText(text, Qt.TextElideMode.ElideRight,
                                             SUF_W - 4))

            _caps(p, lx, y1, "USERNAME", size=9, spacing=1)
            user_text = item["user"] if item else site["domain"]
            _val(y1, user_text, C_TEXT)
            if item:
                _suf(y1, "点一下复制")

            _caps(p, lx, y2, "PASSWORD" if item else "IDENTITY", size=9, spacing=1)
            if item:
                eid = self._entry_id(self._sel_key)
                if self._revealed_now() and eid == self._reveal_id:
                    _val(y2, self._reveal_text, C_GLOW)
                    import time as _t

                    _suf(y2, f"{max(1, int(self._reveal_until - _t.time()))} 秒后隐藏")
                else:
                    dots = "•" * min(item["len"], 12)
                    _val(y2, dots, C_TEXT)
                    if tmpl != "note":
                        _suf(y2, f"{item['len']} 位 · 显形")
            else:
                p.setPen(C_TEXT_OFF)
                p.drawText(vx, y2, f"{sum(it.get('idents') or 1 for it in site['items'])} 种登录方式")

            _caps(p, rx, y1, "STRENGTH", size=9, spacing=1)
            if item and tmpl != "note":
                filled = STRENGTH_SEG.get(item["strength"], 0)
                for i in range(12):
                    seg = QRect(wx + i * 12, y1 - 9, 9, 9)
                    if i < filled:
                        # 点亮的那几格带外溢光，整条读起来像电量条
                        halo = QColor(77, 255, 166, 46)
                        p.fillRect(seg.adjusted(-2, -2, 2, 2), halo)
                        p.fillRect(seg, C_GLOW)
                        p.fillRect(QRect(seg.left(), seg.top(), 9, 3),
                                   QColor(216, 255, 236))
                    else:
                        p.fillRect(seg, QColor("#22262C"))
                p.setFont(font_ui(13, 600))
                p.setPen(QColor("#9FD8BC"))
                p.drawText(wx + 12 * 12 + 10, y1,
                           STRENGTH_TEXT.get(item["strength"], "—"))
            else:
                p.setFont(font_num(13))
                p.setPen(C_TEXT_OFF)
                p.drawText(wx, y1, "—")

        if tmpl != "card":
            _caps(p, rx, y2, "UPDATED", size=9, spacing=1)
            p.setFont(font_num(13))
            p.setPen(C_TEXT_DIM)
            p.drawText(wx, y2, item["updated"] if item else "—")

        # 附加登录方式：详情卡里直接摆出来（掩码），不用进编辑页才知道加了什么
        _lg = (item or {}).get("logins") or []
        if _lg:
            _ox = lx
            p.setFont(font_px(11, 700))
            _fm11 = QFontMetrics(p.font())
            for _i, _l in enumerate(_lg[:3]):
                _t = f"{_l['kind']} {_l['value']}"
                _w = _fm11.horizontalAdvance(_t) + 18
                if _ox + _w > D.right() - 110:
                    p.setPen(C_TEXT_DIM)
                    p.drawText(_ox + 2, top + 136, f"等 {len(_lg)} 种")
                    break
                _cr = QRect(_ox, top + 122, _w, 18)
                p.setPen(QPen(QColor("#3E4A42"), 1))
                p.setBrush(QColor("#20272C"))
                p.drawRoundedRect(_cr, 3, 3)
                p.setPen(QColor("#C3D2C9"))
                p.drawText(_cr, Qt.AlignmentFlag.AlignCenter, _t)
                _ox = _cr.right() + 6

        # 面板下沿：库里那点参数，和锁屏门板上的元信息同一套说法
        sep = top + (148 if _lg else 134)
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(x0, sep, D.right() - 16, sep)
        p.setFont(font_num(10))
        p.setPen(C_TEXT_OFF)
        p.drawText(x0, top + 160, "VAULT   vault.pvault")
        _used = _ago(item.get("used") or "") if item else ""
        if _used:
            p.setPen(QColor("#7E8790"))
            # 15px 之后中英文不再靠字宽留白，位置按实际量宽排，别再贴成
            # "vault.pvault上次用过"（视觉上是一个词）
            _fw = QFontMetrics(p.font()).horizontalAdvance("VAULT   vault.pvault")
            p.drawText(x0 + _fw + 24, top + 160, f"上次用过 {_used}")
        p.setPen(C_TEXT_OFF)
        fm10 = QFontMetrics(font_num(10))
        tail = "AES-256-GCM  ·  Argon2id"
        p.drawText(D.right() - 16 - fm10.horizontalAdvance(tail), top + 160, tail)

        # 浮层里多出来的那块（备注/标签/到期/多种登录方式）：底部卡只有 224 高，
        # 这些信息以前要么塞不进去、要么被挤成省略号，现在浮层有地方就摆出来。
        if self._card_open:
            self._paint_detail_extra(p, D, site, item)

        self._paint_card_keys(p, D)

    def _paint_detail_extra(self, p: QPainter, D: QRect, site: dict, item: dict) -> None:
        """浮层专属：把底部卡塞不下的字段一次列全。"""
        x0 = D.left() + 16
        right = D.right() - 16
        y = D.top() + 196
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(x0, y - 14, right, y - 14)

        rows: list[tuple[str, str, QColor]] = []
        exp = (item or {}).get("exp")
        if exp is not None:
            et, elv = _exp_label(exp, long=True)
            rows.append(("到期", et, C_DANGER if elv == "expired" else C_WARN))
        tags = [str(t) for t in ((item or {}).get("tags") or [])]
        if tags:
            rows.append(("标签", " · ".join(tags), C_TEXT))
        logins = (item or {}).get("logins") or []
        if logins:
            txt = " · ".join(f"{l.get('kind')} {l.get('value')}" for l in logins[:4])
            if len(logins) > 4:
                txt += f" 等 {len(logins)} 种"
            rows.append(("登录方式", txt, C_TEXT))
        used = _ago((item or {}).get("used") or "")
        if used:
            rows.append(("上次使用", used, C_TEXT_DIM))
        if (item or {}).get("template") == "card":
            # 银行卡三行里 VALID 占了右列第二格，更新日期挪到这儿，别再叠字
            rows.append(("更新", str((item or {}).get("updated") or "—"), C_TEXT_DIM))
        rows.append(("条目", str((item or {}).get("label") or "站点")
                     + "  ·  " + str(site.get("domain") or "—"), C_TEXT_DIM))

        lab_w = 92
        for lab, val, col in rows:
            if y > D.bottom() - 96:
                break
            p.setFont(_caps_font(9, 1))
            p.setPen(C_TEXT_OFF)
            p.drawText(QRect(x0, y, lab_w - 10, 22),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lab)
            p.setFont(font_ui(13))
            p.setPen(col)
            p.drawText(QRect(x0 + lab_w, y, right - x0 - lab_w, 22),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(font_ui(13)).elidedText(
                           val, Qt.TextElideMode.ElideRight, right - x0 - lab_w))
            y += 26

    def _paint_gauges(self, p: QPainter) -> None:
        if self._autolock_left is None:
            lock_val, lock_col = f"{self._autolock_min}:00", C_TEXT_DIM
        else:
            s = max(0, int(self._autolock_left))
            lock_val = f"{s // 60}:{s % 60:02d}"
            lock_col = (QColor("#C4553F") if s <= 30
                        else (QColor("#FFC94D") if s <= 60 else C_TEXT))
        items = [
            ("条目", f"{self._entry_count()} 个", C_TEXT),
            ("上次备份", self._backup_text, C_TEXT_DIM),
            ("自动锁定", lock_val, lock_col),
        ]
        gw = (648 - 32) // 3
        for i, (lab, val, col) in enumerate(items):
            paint_gauge(p, QRect(56 + i * (gw + 16), GAUGE_Y, gw, GAUGE_H),
                        lab, val, col)

        p.setFont(font_ui(11))
        p.setPen(C_TEXT_OFF)
        p.drawText(QRect(DOOR.left(), GAUGE_Y + GAUGE_H + 10, DOOR.width(), 20),
                   Qt.AlignmentFlag.AlignHCenter,
                   "↑↓ 选择 · Enter 密码 · Ctrl+Shift+C 账号 · Ctrl+Shift+V 填入 · Esc 返回")

    def _paint_empty(self, p: QPainter) -> None:
        # 空态整组按可视区 196..1240 居中，整组下移 88px
        cw, ch = 220, 280
        cr = QRect(W // 2 - cw // 2, 488, cw, ch)
        p.fillRect(cr, QColor("#15181C"))
        paint_inset(p, cr, depth=2, radius=3)

        p.setPen(QPen(QColor("#343A42"), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(cr.adjusted(10, 10, -10, -10))

        # 门轴
        for hy in (cr.top() + 74, cr.bottom() - 94):
            hr = QRect(cr.left() + 6, hy, 9, 20)
            p.fillRect(hr, QColor("#22262C"))
            paint_bevel(p, hr, raised=True, width=1, radius=1)

        # 转盘
        dc = QPoint(cr.right() - 62, cr.center().y())
        p.setPen(QPen(QColor("#464D56"), 2))
        p.setBrush(QColor("#21252B"))
        p.drawEllipse(dc, 26, 26)
        p.setPen(QPen(QColor("#59616B"), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(dc, 18, 18)
        for k in range(8):
            a = math.radians(k * 45)
            p.drawLine(dc.x() + int(20 * math.cos(a)), dc.y() + int(20 * math.sin(a)),
                       dc.x() + int(24 * math.cos(a)), dc.y() + int(24 * math.sin(a)))

        p.setFont(font_ui(18, 700))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(0, 800, W, 26), Qt.AlignmentFlag.AlignHCenter,
                   "还没有存过东西")
        p.setFont(font_ui(12))
        p.setPen(C_TEXT_OFF)
        p.drawText(QRect(0, 828, W, 20), Qt.AlignmentFlag.AlignHCenter,
                   "先建一个站点，再把账号放进去")

        self._paint_key(p, NEW_BTN, "empty_new", ("empty_new",),
                        icon="new", label="新建站点", font_size=17)

    # ---- 顶栏两侧的小键：左「新建」右「设置」，搜索和锁定键之间 ----
    def _paint_topkeys(self, p: QPainter) -> None:
        self._paint_key(p, NEW_TOP, "new", ("tool", 2), icon="new", label="新建",
                        font_size=15)
        self._paint_key(p, GEAR_TOP, "gear", ("tool", 3),
                        icon="gear",
                        icon_draw=lambda pp, rr, cc: _draw_gear_btn(pp, rr, cc),
                        label="设置", font_size=15)

    # ---- 底部提示 ----
    def _paint_toast(self, p: QPainter) -> None:
        if not self._toast or self._toast_off <= 0:
            return
        fm = QFontMetrics(font_ui(15, 700))
        tw = fm.horizontalAdvance(self._toast)
        w = min(W - 60, tw + 56)
        y = int(1250 + (1.0 - self._toast_off) * 8)
        r = QRect((W - w) // 2, y, w, 40)
        p.save()
        p.setOpacity(min(1.0, self._toast_off * 1.6))
        p.fillRect(r, QColor("#101318"))
        paint_panel(p, r, radius=3)
        paint_glow_line(p, r.left() + 2, r.center().y(),
                        r.left() + 2, r.center().y() + 1,
                        C_GLOW, width=2, spread=8)
        p.setFont(font_ui(15, 700))
        p.setPen(C_GLOW)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._toast)
        p.restore()

    # ---- 证件详情卡：字段行 / 照片缩略图 / 重新识别 · 编辑 ----
    def _paint_doc_detail(self, p: QPainter, D: QRect, site: dict, item: dict) -> None:
        t = item["template"]
        x0 = D.left() + 16
        top = D.top()
        _caps(p, x0, top + 20, "SELECTED", spacing=2)

        # 右上角：到期状态（复用既有视觉）；没快到期就写可编辑提示
        _sel_exp = item.get("exp")
        if _exp_urgent(_sel_exp):
            _et, _elv = _exp_label(_sel_exp, long=True)
            _ec = C_DANGER if _elv == "expired" else C_WARN
            p.setFont(font_ui(12, 700))
            p.setPen(_ec)
            p.drawText(QRect(D.left(), top + 8, D.width() - 32, 18),
                       Qt.AlignmentFlag.AlignRight, _et)
        else:
            p.setPen(C_TEXT_OFF)
            if not self._card_open:
                p.drawText(QRect(D.left(), top + 8, D.width() - 32, 18),
                           Qt.AlignmentFlag.AlignRight, "可编辑 · F2")

        # 标题：label 已含类型名/持有人时不再重复拼类型名
        f = font_ui(20, 700)
        p.setFont(f)
        p.setPen(C_TEXT)
        type_name = doc_types.label(t, doc_rows.lang())
        lab = item["label"]
        p.drawText(x0, top + 46, lab)
        fw = QFontMetrics(f).horizontalAdvance(lab)
        if not lab.startswith(type_name):
            p.setFont(font_ui(13))
            p.setPen(C_TEXT_DIM)
            p.drawText(x0 + fw + 10, top + 46, "·  " + type_name)

        # 字段行：两列排布，敏感字段默认掩码，点值区临时显形 8 秒
        specs = doc_rows.field_specs(t, item.get("doc_vals") or {})
        eid = item.get("id") or ""
        revealed = self._revealed_now() and eid == self._reveal_id
        colw = (D.width() - 32) // 2
        # 标签列宽按本卡各列标签实测宽度取 max+10（上限 120）；值列 x 跟着走
        lab_font = _caps_font(9, 1)
        fm_lab = QFontMetrics(lab_font)

        def _col_w(col: int) -> int:
            ws = [fm_lab.horizontalAdvance(sp["label"])
                  for i, sp in enumerate(specs) if i % 2 == col]
            return min(120, (max(ws) + 10) if ws else 92)

        lab_w_by_col = [_col_w(0), _col_w(1)]
        for i, sp in enumerate(specs):
            col = i % 2
            rowi = i // 2
            x = x0 + col * colw
            lab_w = lab_w_by_col[col]
            y = top + 72 + rowi * doc_rows.DOC_FIELD_H
            p.setFont(lab_font)
            p.setPen(C_TEXT_OFF)
            p.drawText(QRect(x, y, lab_w - 10, doc_rows.DOC_FIELD_H),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       fm_lab.elidedText(sp["label"], Qt.TextElideMode.ElideRight,
                                         lab_w - 10))
            if sp["secret"] and revealed and sp["key"] == self._reveal_field:
                value = self._reveal_text
                val_col = C_GLOW
            else:
                value = sp["masked"]
                val_col = C_TEXT
            is_empty = not str(sp["raw"]).strip()
            if is_empty:
                value = "—"
                val_col = C_TEXT_OFF
            p.setFont(font_num(13))
            p.setPen(val_col)
            vrect = QRect(x + lab_w, y, colw - lab_w - 30, doc_rows.DOC_FIELD_H)
            p.drawText(vrect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       value)
            # 复制图标盒 20×20、与值留 8px；空值不画可点图标
            show_icon = sp["copyable"] and not is_empty
            if show_icon:
                _vw = QFontMetrics(font_num(13)).horizontalAdvance(value)
                _cx = min(x + colw - 20, x + lab_w + _vw + 8)
                crect = QRect(_cx, y + (doc_rows.DOC_FIELD_H - 20) // 2, 20, 20)
                _icon(p, "copy", crect, C_TEXT_DIM, QColor("#1B1E23"), pen_w=1.6)
            else:
                crect = QRect()
            self._doc_field_hits.append((sp["key"], vrect, crect))

        # 照片缩略图：最多 4 张 64×64 + 「共 N 张」
        # y 跟着字段行的真实底边走：以前写死 top+156，字段一多就压在一起
        doc_photos = item.get("photos") or []
        n_rows = (len(specs) + 1) // 2
        py = top + 72 + n_rows * doc_rows.DOC_FIELD_H + 10
        if doc_photos:
            for i, payload in enumerate(doc_photos[:4]):
                pr = QRect(x0 + i * (doc_rows.DOC_THUMB + doc_rows.DOC_THUMB_GAP),
                           py, doc_rows.DOC_THUMB, doc_rows.DOC_THUMB)
                # 1px 外描边 + 四角 4px 圆角 + 内侧 1px 高光
                p.fillRect(pr, QColor("#1B1E23"))
                p.setPen(QPen(QColor(158, 170, 184, 50), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(pr, 4, 4)
                p.setPen(QPen(QColor(255, 255, 255, 20), 1))
                p.drawLine(pr.left() + 3, pr.top() + 2, pr.right() - 3, pr.top() + 2)
                pm = photos.thumbnail(payload, doc_rows.DOC_THUMB)
                if pm is not None and not pm.isNull():
                    inner = pr.adjusted(4, 4, -4, -4)
                    scaled = pm.scaled(inner.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
                    p.drawPixmap(inner.left() + (inner.width() - scaled.width()) // 2,
                                 inner.top() + (inner.height() - scaled.height()) // 2, scaled)
                self._doc_photo_hits.append((i, pr))
            # 「共 N 张」与右侧动作键同一水平中线
            p.setFont(font_num(11))
            p.setPen(C_TEXT_OFF)
            p.drawText(QRect(x0 + 4 * (doc_rows.DOC_THUMB + doc_rows.DOC_THUMB_GAP) + 6,
                             py, 130, doc_rows.DOC_THUMB),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"共 {len(doc_photos)} 张")

        # 小入口：编辑（沿用 item_edit）；重新识别仅证件且有条目照片时才显示
        edit_r = QRect(D.right() - 16 - 84, py + 17, 84, 30)
        doc_on = bool(self._entry_id(self._sel_key))
        self._paint_key(p, edit_r, "doc_action:edit", ("doc_action", "edit"),
                        label="编辑", font_size=14, enabled=doc_on)
        self._doc_action_hits["edit"] = edit_r
        self._btn.add("doc_action:edit", edit_r, enabled=doc_on)
        if doc_photos:
            ocr_r = QRect(edit_r.left() - 110 - 10, py + 17, 110, 30)
            self._paint_key(p, ocr_r, "doc_action:ocr", ("doc_action", "ocr"),
                            label="重新识别", font_size=14, enabled=doc_on)
            self._doc_action_hits["ocr"] = ocr_r
            self._btn.add("doc_action:ocr", ocr_r, enabled=doc_on)

    # ---- 详情卡底部的两个动作键 ----
    def _paint_card_keys(self, p: QPainter, D: QRect | None = None) -> None:
        fl, op, cp, hs = self._card_btns(D)
        self._paint_key(p, fl, "card_fill", ("card_fill",), icon="type",
                        label="一键填入", font_size=16,
                        enabled=self._is_enabled(("card_fill",)))
        self._paint_key(p, op, "open", ("tool", 0), icon="open",
                        label="打开网站", font_size=16,
                        enabled=self._is_enabled(("tool", 0)))
        self._paint_key(p, cp, "copy", ("tool", 1), icon="copy",
                        label="复制密码", font_size=16,
                        enabled=self._is_enabled(("tool", 1)))
        if hs is not None:
            item = self._selected()[1] or {}
            self._paint_key(p, hs, "hist", ("hist",), icon="hist",
                            label=f"改过 {int(item.get('hist') or 0)} 次",
                            font_size=15)


# --------------------------------------------------------------------------
# 离屏自测入口
# --------------------------------------------------------------------------
def _render(out: str, *, empty: bool = False, collapse: bool = False,
            crop: bool = False) -> bool:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, C_DEEP)
    pal.setColor(QPalette.ColorRole.WindowText, C_TEXT)
    app.setPalette(pal)

    scr = ListScreen(empty=empty, collapse_first=collapse)
    scr.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    scr.show()
    app.processEvents()

    pix = scr.grab()
    folder = os.path.dirname(out)
    if folder:
        os.makedirs(folder, exist_ok=True)
    ok = pix.save(out, "PNG")
    print(f"shot={'ok' if ok else 'FAILED'} size={pix.width()}x{pix.height()} -> {out}")

    if crop and ok:
        base = os.path.splitext(out)[0]
        bands = {"top": QRect(0, 0, W, 430),
                 "mid": QRect(0, 700, W, 380),
                 "bot": QRect(0, 1180, W, 160)}
        for tag, r in bands.items():
            pix.copy(r).save(f"{base}_{tag}.png", "PNG")
            print(f"  crop -> {base}_{tag}.png")
    return bool(ok)


def main() -> int:
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "shots", "list_v1.png")
    empty = collapse = crop = False
    for a in sys.argv[1:]:
        if a == "--empty":
            empty = True
        elif a == "--collapsed":
            collapse = True
        elif a == "--crop":
            crop = True
        elif a.startswith("--out="):
            out = a[6:]
    return 0 if _render(out, empty=empty, collapse=collapse, crop=crop) else 1


if __name__ == "__main__":
    raise SystemExit(main())

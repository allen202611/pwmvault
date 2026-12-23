"""观感基座：色板、字体、材质生成。

所有质感都用 QPainter 画，不走 QSS —— QSS 表达能力到不了拉丝钢和内凹边。
规格见 D:\\PwmVault\\design\\S0观感规格_v1.md
"""
from __future__ import annotations

import math
import random
from functools import lru_cache

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

# --------------------------------------------------------------------------
# 色板（规格 §2.1）
# --------------------------------------------------------------------------
C_DEEP = QColor("#14161A")      # 背板最深
C_PANEL = QColor("#1E2126")     # 主面板
C_BRUSH = QColor("#2A2E35")     # 拉丝高光
C_EDGE_HI = QColor("#3A4048")   # 边框高光
C_EDGE_LO = QColor("#0B0D10")   # 边框暗影
C_TEXT = QColor("#E6E8EB")
C_TEXT_DIM = QColor("#B0B7BF")   # 次要文字：原来 #9AA0A8 在拉丝底上偏灰，提亮一档
# 三档弱化字：0.7.19 起最弱一档也要过 4.5:1（原来 #6E757E 在 #1E2126 上只有 3.47:1，
# 而 15px 是辅助说明的落脚点，太灰就等于看不清）。#8A929B 实测 5.12:1。
C_TEXT_OFF = QColor("#8A929B")
C_LABEL = QColor("#D3D9E0")     # 表单标签：比正文略暗一点点，但要压得住背景颗粒
C_OK = QColor("#4FB477")        # 安全绿，全界面唯一彩色
C_GLOW_RED = QColor("#FF5C5C")  # 荧光红：错误态的"通电红"
C_GLOW = QColor("#4DFFA6")      # 荧光绿核心：只用于发光点/线，不做大面积填充
C_WARN = QColor("#D9A441")
C_DANGER = QColor("#C4553F")


# --------------------------------------------------------------------------
# 灯效：辉光（Qt 没有模糊，用多层粗描边叠出光晕）
# --------------------------------------------------------------------------
def paint_glow_line(p: QPainter, x1: float, y1: float, x2: float,
                    y2: float, color: QColor = C_GLOW,
                    width: int = 2, spread: int = 9) -> None:
    p.save()
    for w, a in ((spread, 26), (max(2, int(spread * 0.6)), 62),
                 (max(2, int(spread * 0.3)), 130)):
        c = QColor(color)
        c.setAlpha(a)
        p.setPen(QPen(c, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(int(x1), int(y1), int(x2), int(y2))
    c = QColor(color)
    p.setPen(QPen(c, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(int(x1), int(y1), int(x2), int(y2))
    # 最核心一条近白色，模拟灯管过曝
    hot = QColor(225, 255, 240)
    p.setPen(QPen(hot, 1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(int(x1), int(y1), int(x2), int(y2))
    p.restore()


def paint_state_key(p: QPainter, rect: QRect, color: QColor, label: str,
                    font_size: int = 15) -> None:
    """状态键：一块实体小键帽，左端嵌一颗指示灯，右侧是发光的同色状态字。

    锁屏右上与列表右上都用这一个，形态才一致：灯亮什么色，字就是什么色。
    """
    p.save()
    # 先翻成当前语言，再量宽度——画的时候 QPainter 还会再翻一次（英文不再命中，安全）
    try:
        import i18n as _i18n

        label = _i18n.tr(label)
    except Exception:
        pass
    # 键帽本体：比背景亮一档，带内凹（按下感留在交互层做）
    paint_panel(p, rect, radius=3, base_hex="#242930", inset=False)
    p.setPen(QPen(QColor(126, 140, 158, 96), 1))
    p.drawLine(rect.left() + 5, rect.top() + 1, rect.right() - 5, rect.top() + 1)
    p.setPen(QPen(QColor(0, 0, 0, 150), 1))
    p.drawLine(rect.left() + 5, rect.bottom() - 1, rect.right() - 5,
               rect.bottom() - 1)

    # 灯座凹坑 + 灯芯：灯放大，字和灯作为一组整体居中
    f = font_ui(font_size, 700)
    fm = QFontMetrics(f)
    tw = fm.horizontalAdvance(label)
    lamp_r = 11                       # 灯座半径（原来 8）
    gap = 11
    # 英文比中文长（UNLOCKED vs 已解锁），装不下就自动降字号，别把字切掉
    avail = rect.width() - 16
    size = font_size
    while lamp_r * 2 + gap + tw > avail and size > 11:
        size -= 1
        f = font_ui(size, 700)
        fm = QFontMetrics(f)
        tw = fm.horizontalAdvance(label)
    total = lamp_r * 2 + gap + tw
    lx = rect.center().x() - total // 2 + lamp_r
    cy = rect.center().y()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 195))
    p.drawEllipse(QPoint(lx, cy), lamp_r, lamp_r)
    p.setBrush(QColor(color.red(), color.green(), color.blue(), 52))
    p.drawEllipse(QPoint(lx, cy), lamp_r - 2, lamp_r - 2)
    paint_glow_dot(p, lx, cy, r=lamp_r - 5, color=color, spread=15)

    # 状态字：四向淡光晕 + 实色芯，读起来是自己发光的
    p.setFont(f)
    tr = QRect(lx + lamp_r + gap, rect.top(), tw + 2, rect.height())
    align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    halo = QColor(color)
    halo.setAlpha(78)
    p.setPen(halo)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        p.drawText(tr.adjusted(dx, dy, dx, dy), align, label)
    p.setPen(color)
    p.drawText(tr, align, label)
    p.restore()


def paint_glow_dot(p: QPainter, cx: float, cy: float, r: int = 3,
                   color: QColor = C_GLOW, spread: int = 12) -> None:
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for rr, a in ((spread, 22), (max(2, int(spread * 0.55)), 58),
                  (max(2, int(spread * 0.28)), 115)):
        c = QColor(color)
        c.setAlpha(a)
        p.setBrush(c)
        p.drawEllipse(QPoint(int(cx), int(cy)), int(rr), int(rr))
    c = QColor(color)
    p.setBrush(c)
    p.drawEllipse(QPoint(int(cx), int(cy)), r, r)
    p.setBrush(QColor(232, 255, 244))
    p.drawEllipse(QPoint(int(cx), int(cy)), max(1, r - 1), max(1, r - 1))
    p.restore()

# --------------------------------------------------------------------------
# 字体（规格 §2.4）
# --------------------------------------------------------------------------
FONT_UI = "Microsoft YaHei UI"
FONT_NUM = "Consolas"

# --------------------------------------------------------------------------
# 字号阶梯（全应用唯一一套，0.7.19 起禁止任意字号）
#
# 五级，设计画布 px。font_ui / font_px / font_num 三个入口都把传入值 snap 到
# 阶梯上，所以就算某处还写着 12 或 32，出来的一定是这五档之一。
#   L1 辅助说明 15  行说明、状态字、占位、单位
#   L2 正文     17  正文、行标题、按钮字
#   L3 强调     20  数值、主键字、分组内的重点
#   L4 分区标题 23  分组标题、页头标题
#   L5 大标题   27  每屏只有一处：页面标题
# 窗口在竖屏 900×1440 上按 1.0 渲染（见 main._pick_screen_and_scale），
# 最坏情况整体 0.8 缩放：15×0.8 = 12px，仍然 ≥ 可读下限。
# --------------------------------------------------------------------------
L_LADDER: tuple[int, ...] = (15, 17, 20, 23, 27)
L_AUX, L_BODY, L_EMPH, L_SECTION, L_TITLE = L_LADDER

#: 25 / 27 之外的级别字重是固定的；见 snap_weight
_WEIGHT_BY_LEVEL = {L_EMPH: 600, L_SECTION: 700, L_TITLE: 800}

#: 旧的全局字号系数，0.7.19 起字号由阶梯决定，这里只为兼容旧调用保留。
TEXT_K = 1.0

#: 可读下限：最小级 × 整体缩放 不得低于这个物理像素（0.7.20 小屏保护）
MIN_READABLE_PX = 12.0

#: 当前整体渲染缩放（等于 QT_SCALE_FACTOR），由 main._fit_scale 写进来。
#: 不重排布局，只保证"字最终落在屏幕上的物理像素"够大。
_RENDER_SCALE = 1.0


def set_render_scale(scale: float) -> None:
    """记录整体缩放；字号阶梯不动，只影响最小级的兜底。"""
    global _RENDER_SCALE
    try:
        v = float(scale)
    except (TypeError, ValueError):
        v = 1.0
    _RENDER_SCALE = v if v > 0.05 else 1.0


def render_scale() -> float:
    return _RENDER_SCALE


def min_level() -> int:
    """当前缩放下还能看清的最小一级。

    1080 单屏整窗只按 0.74 渲染时，15×0.74 = 11.1px 不够，抬到 17 —— 17×0.74
    = 12.58px 达标。抬级而不是抬缩放，窗口尺寸和版面一律不动。
    """
    need = MIN_READABLE_PX / max(_RENDER_SCALE, 1e-6)
    for v in L_LADDER:
        if v + 1e-9 >= need:
            return v
    return L_LADDER[-1]


def min_physical_px() -> float:
    """最小级实际落到屏幕上的像素数（= 级 × 缩放）。"""
    return round(min_level() * _RENDER_SCALE, 2)


def snap_px(size: float) -> int:
    """把任意字号吸到阶梯上：取最近一级，等距时取小的那级。

    落点再抬到 min_level()：小屏缩放很低时，最小级自动升一档，
    保证最小字在屏幕上仍有 12 物理像素（见 MIN_READABLE_PX）。
    """
    try:
        s = float(size)
    except (TypeError, ValueError):
        return max(L_BODY, min_level())
    best = L_LADDER[0]
    for v in L_LADDER:
        if abs(v - s) < abs(best - s) - 1e-9:
            best = v
    return max(best, min_level())


def snap_weight(px: int, weight: int) -> int:
    """字重跟着层级走：粗体只出现在强调及以上，小字不许自己加粗。

    15 / 17 级：常规 400，控件（按钮、键帽）想强调最多 600；
    20 级 600，23 级 700，27 级 800。层级由"字号 + 字重"两条通道一起表达，
    避免以前 12px 也用 700、跟 20px 正文抢注意力的情况。
    """
    try:
        w = int(weight)
    except (TypeError, ValueError):
        w = 400
    if px <= L_BODY:
        return 600 if w >= 600 else 400
    return _WEIGHT_BY_LEVEL.get(px, 600)


def set_text_scale(k: float) -> None:  # 兼容旧接口：字号不再整体缩放
    """保留函数名，避免老调用报错；字号阶梯不跟着动。"""
    return None


def text_scale() -> float:
    return 1.0


def _mk(size: float, weight: int, family: str) -> QFont:
    px = snap_px(size)
    f = QFont(family)
    # 固定像素而不是 pt：画布是固定 760×1340，px 才是唯一可预期的口径
    f.setPixelSize(px)
    f.setWeight(QFont.Weight(snap_weight(px, weight)))
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    f.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    return f


def font_ui(size: int = 17, weight: int = 400) -> QFont:
    """界面字体。size 会被吸到五级阶梯上（见 L_LADDER）。"""
    return _mk(size, weight, FONT_UI)


def font_px(px: int = 15, weight: int = 500) -> QFont:
    """同 font_ui，名字留着是历史原因：两者现在完全等价。"""
    return _mk(px, weight, FONT_UI)


def font_num(size: int = 17, weight: int = 400) -> QFont:
    """等宽数字（Consolas），字号同样吸到阶梯上。"""
    return _mk(size, weight, FONT_NUM)


# --------------------------------------------------------------------------
# 按钮四态（0.7.20）：全应用按钮只走这一个绘制入口
#
# 以前每个页面自己画按钮，只有"亮/暗"两态，禁用态各页写法不一（有的只压暗
# 底板、有的灰字、有的一点反应都没有）。这里一次性定义四态，页面只报"我是
# normal / hover / pressed / disabled"，怎么画由这里说了算。
#   normal   常态
#   hover    悬停：底板 +10，字不提亮（不提亮才分得清"亮着"和"按下去"）
#   pressed  按下：底板 -14，整块下沉 1px，内凹
#   disabled 禁用：底板压到 #191C21、去灯管、去外圈描边、字降到 #7B838C
# --------------------------------------------------------------------------
BTN_NORMAL = "normal"
BTN_HOVER = "hover"
BTN_PRESSED = "pressed"
BTN_DISABLED = "disabled"

_BTN_BASE = "#22262C"
_BTN_BASE_ACCENT = "#243029"
_BTN_BASE_DANGER = "#2C2224"
_BTN_BASE_OFF = "#191C21"
_BTN_FG_OFF = QColor("#7B838C")


def btn_state(*, hover: bool = False, pressed: bool = False,
              enabled: bool = True) -> str:
    """三路输入归一成四态：禁用压过一切，按下压过悬停。"""
    if not enabled:
        return BTN_DISABLED
    if pressed:
        return BTN_PRESSED
    if hover:
        return BTN_HOVER
    return BTN_NORMAL


def _tint(hexstr: str, delta: int) -> str:
    c = QColor(hexstr)
    return QColor(
        max(0, min(255, c.red() + delta)),
        max(0, min(255, c.green() + delta)),
        max(0, min(255, c.blue() + delta)),
    ).name()


def paint_btn(p: QPainter, rect: QRect, text: str = "", *,
              state: str = BTN_NORMAL, accent: bool = False,
              danger: bool = False, font: QFont | None = None,
              icon: str | None = None, icon_draw=None,
              text_color: QColor | None = None,
              kind: str = "panel", radius: int = 3,
              sink: float = 0.0) -> QRect:
    """画一颗按钮，返回实际绘制的矩形（按下时下沉 1px）。

    kind="panel"：整块键帽+居中字（页脚取消/保存、回收站恢复、面板按钮）
    kind="key"  ：顶部小键，左边一枚线性图标 + 带光晕的字（新建/设置）
    icon_draw   ：回调 (p, icon_rect, color) —— 页面自带矢量图标时用
    """
    pressed = state == BTN_PRESSED
    hover = state == BTN_HOVER
    on = state != BTN_DISABLED

    base = _BTN_BASE_ACCENT if accent else (_BTN_BASE_DANGER if danger else _BTN_BASE)
    if not on:
        base = _BTN_BASE_OFF
    elif pressed:
        base = _tint(base, -14)
    elif hover:
        base = _tint(base, 10)

    dy = int(round(sink)) if sink else (1 if pressed else 0)
    r = QRect(rect).translated(0, dy)

    paint_panel(p, r, radius=radius, base_hex=base, inset=pressed or not on)

    # 外圈描边：只给能点的键描一圈，禁用态不描（看起来就是块死板）
    if on:
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(158, 170, 184, 70 if hover else 40), 1))
        p.drawRoundedRect(r.adjusted(0, 0, -1, -1), radius, radius)

    # 灯管：accent 主行动（绿）/ danger（红），禁用时整根不画
    if accent and on:
        tube = C_GLOW_RED if danger else C_GLOW
        paint_glow_line(p, r.left() + 2, r.top() + 10, r.left() + 2,
                        r.bottom() - 10, tube, width=2,
                        spread=6 if pressed else 10)

    col = text_color
    if col is None:
        if not on:
            col = _BTN_FG_OFF
        elif accent:
            col = C_GLOW_RED if danger else C_GLOW
        elif danger:
            col = C_GLOW_RED if hover else C_DANGER
        else:
            col = C_TEXT if not pressed else C_TEXT_DIM

    f = font or font_ui(17, 800 if accent else 600)

    if kind == "key" or icon or icon_draw:
        fm = QFontMetrics(f)
        iw = 18 if (icon or icon_draw) else 0
        gap = 8 if iw else 0
        tw = fm.horizontalAdvance(text)
        total = iw + gap + tw
        # 固定坐标的键装不下就降字号（英文比中文长）
        size = f.pixelSize()
        while total > r.width() - 12 and size > min_level():
            size -= 1
            f = QFont(f)
            f.setPixelSize(size)
            fm = QFontMetrics(f)
            tw = fm.horizontalAdvance(text)
            total = iw + gap + tw
        x = r.center().x() - total // 2
        if iw:
            ir = QRect(x, r.center().y() - 9, 18, 18)
            if icon_draw is not None:
                icon_draw(p, ir, col)
            elif icon:
                _draw_btn_icon(p, icon, ir, col, QColor(base))
            x += iw + gap
        p.setFont(f)
        ty = r.center().y() + fm.ascent() // 2 - 2
        if on and not pressed:
            # 字外一圈淡绿描边：让键帽上的字"亮起来"，不是涂绿
            halo = QColor(77, 255, 166, 66 if hover else 46)
            p.setPen(halo)
            for dx, ddy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                p.drawText(x + dx, ty + ddy, text)
        p.setPen(col)
        p.drawText(x, ty, text)
    else:
        p.setFont(f)
        p.setPen(col)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
    return r


def _draw_btn_icon(p: QPainter, name: str, r: QRect, col: QColor,
                   bg: QColor) -> None:
    """键帽上的极简线性图标：Plus / 齿轮 / 箭头。找不到就画个点。"""
    p.save()
    p.setPen(QPen(col, 2 if name != "dot" else 4,
                  Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    cx, cy = r.center().x(), r.center().y()
    if name in ("plus", "new"):
        p.drawLine(r.left() + 3, cy, r.right() - 3, cy)
        p.drawLine(cx, r.top() + 3, cx, r.bottom() - 3)
    elif name in ("gear", "settings"):
        p.drawEllipse(QPoint(cx, cy), 4, 4)
        for k in range(8):
            a = math.radians(k * 45)
            p.drawLine(cx + int(6 * math.cos(a)), cy + int(6 * math.sin(a)),
                       cx + int(8 * math.cos(a)), cy + int(8 * math.sin(a)))
    elif name in ("arrow", "right"):
        p.drawLine(r.left() + 3, cy, r.right() - 4, cy)
        p.drawLine(r.right() - 8, cy - 4, r.right() - 4, cy)
        p.drawLine(r.right() - 8, cy + 4, r.right() - 4, cy)
    else:
        p.setPen(QPen(col, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPoint(cx, cy)
    p.restore()


def btn_qss(*, base: str = _BTN_BASE, fg: str = "#DEE1E5",
            accent: str = "#4DFFA6") -> str:
    """原生 QPushButton 的统一四态样式（给必须用原生按钮的对话框）。

    自绘按钮走 paint_btn；原生按钮一律用这一份，页面里不许再写内联 QSS。
    """
    return (
        f"QPushButton{{background:{base};color:{fg};"
        f"border:1px solid #333A42;border-radius:3px;padding:6px 14px;}}"
        f"QPushButton:hover{{background:{_tint(base, 10)};"
        f"border-color:{accent};color:{accent};}}"
        f"QPushButton:pressed{{background:{_tint(base, -14)};"
        f"border-color:{_tint(accent, -40)};color:{_tint(accent, -30)};}}"
        f"QPushButton:checked{{background:#1E3A2B;border-color:{accent};"
        f"color:#8FF0B8;}}"
        f"QPushButton:disabled{{background:{_BTN_BASE_OFF};"
        f"color:{_BTN_FG_OFF.name()};border-color:#262B31;}}"
    )


# --------------------------------------------------------------------------
# 材质：竖向拉丝钢
# --------------------------------------------------------------------------
# 按钮四态各自一种底板色 → 键帽缓存条目变多，给足 128 条免得每帧重建
@lru_cache(maxsize=128)
def brushed_metal(width: int, height: int, base_hex: str = "#1E2126",
                  seed: int = 7) -> QPixmap:
    """竖向拉丝。

    有 AI 材质就铺真实纹理（低对比、SoftLight），没有再回落到逐列抖动。
    """
    try:
        import ui_tex

        tex = ui_tex.tile("steel", contrast=0.5, vertical=True)
        if tex is not None:
            pm = QPixmap(max(1, width), max(1, height))
            pm.fill(QColor(base_hex))
            tp = QPainter(pm)
            # 只用 Multiply 压暗：暗色界面里任何"提亮型"混合都会把板子雾化
            tp.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            tp.setOpacity(0.08)
            tp.drawTiledPixmap(0, 0, width, height, tex)
            tp.end()
            return pm
    except Exception:
        pass

    base = QColor(base_hex)
    rnd = random.Random(seed)
    strip = QImage(width, 1, QImage.Format.Format_RGB32)

    for x in range(width):
        # 每列亮度抖动 ±3%，保持色相不漂
        jitter = rnd.randint(-3, 3)
        # 每 56px 一根研磨亮线（细而弱，否则会变成条纹）
        if x % 56 == 0:
            jitter += 3
        elif x % 56 == 1:
            jitter += 1
        c = QColor(
            max(0, min(255, base.red() + jitter)),
            max(0, min(255, base.green() + jitter)),
            max(0, min(255, base.blue() + jitter)),
        )
        strip.setPixelColor(x, 0, c)

    return QPixmap.fromImage(strip.scaled(width, height))


# --------------------------------------------------------------------------
# 材质：噪点（消除"数字平滑感"，真实照片永远有颗粒）
# --------------------------------------------------------------------------
@lru_cache(maxsize=2)
def noise_tile(size: int = 160, seed: int = 91) -> QPixmap:
    rnd = random.Random(seed)
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    for y in range(size):
        for x in range(size):
            v = rnd.randint(0, 255)
            img.setPixelColor(x, y, QColor(v, v, v, 255))
    return QPixmap.fromImage(img)


@lru_cache(maxsize=6)
def noise_layer(width: int, height: int, seed: int = 91) -> QPixmap:
    """按尺寸缓存一整块灰度噪点，避免每帧重新平铺（列表屏滚动时很关键）。"""
    tilepm = noise_tile(seed=seed)
    pm = QPixmap(max(1, width), max(1, height))
    pm.fill(QColor(128, 128, 128))
    tp = QPainter(pm)
    tp.drawTiledPixmap(0, 0, width, height, tilepm)
    tp.end()
    return pm


def paint_noise(p: QPainter, rect: QRect, alpha: int = 9) -> None:
    """SoftLight 噪点：亮处提一点、暗处压一点，整体亮度几乎不动。"""
    pm = noise_layer(rect.width(), rect.height())
    p.save()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SoftLight)
    p.setOpacity(alpha / 100.0)
    p.drawPixmap(rect.topLeft(), pm)
    p.restore()


# --------------------------------------------------------------------------
# 材质：边缘内凹 / 凸起
# --------------------------------------------------------------------------
def paint_bevel(p: QPainter, rect: QRect, *, raised: bool = False,
                width: int = 1, radius: int = 2) -> None:
    """左上亮右下暗 = 凸起；反过来 = 内凹。"""
    hi, lo = (C_EDGE_HI, C_EDGE_LO) if raised else (C_EDGE_LO, C_EDGE_HI)
    r = rect.adjusted(0, 0, -1, -1)

    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)

    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)

    # 先整体描暗影
    p.setPen(QPen(lo, width))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)

    # 再把左、上两条重画成高光，形成斜向光
    p.setPen(QPen(hi, width))
    p.drawLine(r.left(), r.bottom() - radius, r.left(), r.top() + radius)
    p.drawLine(r.left() + radius, r.top(), r.right() - radius, r.top())
    p.restore()


def paint_inset(p: QPainter, rect: QRect, depth: int = 2, radius: int = 2) -> None:
    """内凹槽：外圈暗影 + 槽底反光 + 壁厚，看起来是真挖下去的，不是一层浅灰。"""
    p.save()
    r = rect.adjusted(0, 0, -1, -1)
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)

    # 外圈暗影（左上压重）
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#040608"), max(1, depth)))
    p.drawPath(path)

    # 槽底反光：光从左上进来，右下内壁会亮
    p.setPen(QPen(QColor(126, 138, 152, 105), 1))
    p.drawLine(r.left() + radius, r.bottom() - 1, r.right() - radius, r.bottom() - 1)
    p.drawLine(r.right() - 1, r.top() + radius, r.right() - 1, r.bottom() - radius)

    # 壁厚：往里再压一道，做出"槽有深度"
    if depth >= 2:
        inner = r.adjusted(2, 2, -2, -2)
        p.setPen(QPen(QColor(0, 0, 0, 165), 1))
        p.drawRoundedRect(inner, max(1, radius - 1), max(1, radius - 1))
    p.restore()


# --------------------------------------------------------------------------
# 材质：右下暗角（规格 §2.3）
# --------------------------------------------------------------------------
def paint_vignette(p: QPainter, rect: QRect, strength: int = 120) -> None:
    cx = rect.center().x()
    cy = rect.center().y()
    radius = max(rect.width(), rect.height()) * 0.78
    grad = QRadialGradient(cx, cy, radius)
    grad.setColorAt(0.0, QColor(0, 0, 0, 0))
    grad.setColorAt(0.72, QColor(0, 0, 0, 0))
    grad.setColorAt(1.0, QColor(0, 0, 0, strength))
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(grad))
    p.drawRect(rect)
    p.restore()


# --------------------------------------------------------------------------
# 材质：面板（拉丝底 + 内凹边）
# --------------------------------------------------------------------------
def paint_panel(p: QPainter, rect: QRect, *, radius: int = 3,
                base_hex: str = "#1E2126", inset: bool = True) -> None:
    brushed = brushed_metal(max(1, rect.width()), max(1, rect.height()), base_hex)
    path = QPainterPath()
    path.addRoundedRect(rect.adjusted(0, 0, -1, -1), radius, radius)

    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setClipPath(path)
    p.drawPixmap(rect.topLeft(), brushed)
    p.restore()

    if inset:
        paint_inset(p, rect, radius=radius)
    else:
        paint_bevel(p, rect, raised=True, radius=radius)


# --------------------------------------------------------------------------
# 材质：金属圆盘（柜门用）
# --------------------------------------------------------------------------
def paint_disc(p: QPainter, center: QPoint, radius: int,
               opacity: float = 1.0, alert: bool = False) -> None:
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setOpacity(opacity)

    # 盘下方投影：多层同心椭圆模拟软阴影；最里面一层压重，做出接触阴影
    p.setPen(Qt.PenStyle.NoPen)
    for dr, alpha in ((18, 16), (11, 26), (6, 44), (2, 78)):
        p.setBrush(QColor(0, 0, 0, alpha))
        p.drawEllipse(center + QPoint(1, 7), radius + dr, radius + dr)

    # 盘体：左上强光、右下压暗
    grad = QRadialGradient(center.x() - radius * 0.34,
                           center.y() - radius * 0.38, radius * 1.55)
    grad.setColorAt(0.0, QColor("#40474F"))
    grad.setColorAt(0.42, QColor("#272C33"))
    grad.setColorAt(0.78, QColor("#191D22"))
    grad.setColorAt(1.0, QColor("#131619"))
    p.setBrush(QBrush(grad))
    p.drawEllipse(center, radius, radius)

    # 真实金属颗粒（圆内裁剪），只压暗一点点，避免盘面变成一块平滑渐变
    try:
        import ui_tex

        disc_clip = QPainterPath()
        disc_clip.addEllipse(center, radius - 1, radius - 1)
        ui_tex.overlay(
            p,
            QRect(center.x() - radius, center.y() - radius, radius * 2, radius * 2),
            "alu", opacity=0.24, contrast=0.42, clip=disc_clip,
        )
    except Exception:
        pass

    # 环境反射：抛光面会映出周围 —— 左上镜面高光、顶部冷光带、底部地面反光
    p.save()
    refl_clip = QPainterPath()
    refl_clip.addEllipse(center, radius - 1, radius - 1)
    p.setClipPath(refl_clip)
    p.setPen(Qt.PenStyle.NoPen)

    hi = QRadialGradient(
        center.x() - radius * 0.36, center.y() - radius * 0.44, radius * 0.95
    )
    hi.setColorAt(0.0, QColor(255, 255, 255, 26))
    hi.setColorAt(0.5, QColor(255, 255, 255, 9))
    hi.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(QBrush(hi))
    p.drawEllipse(center, radius, radius)

    band = QLinearGradient(0, center.y() - radius, 0, center.y() + radius * 0.25)
    band.setColorAt(0.0, QColor(158, 182, 208, 36))
    band.setColorAt(0.5, QColor(152, 174, 198, 0))
    p.setBrush(QBrush(band))
    p.drawEllipse(center, radius, radius)

    bottom = QLinearGradient(0, center.y() + radius * 0.28, 0, center.y() + radius)
    bottom.setColorAt(0.0, QColor(0, 0, 0, 0))
    bottom.setColorAt(1.0, QColor(0, 0, 0, 74))
    p.setBrush(QBrush(bottom))
    p.drawEllipse(center, radius, radius)
    p.restore()

    # 喷砂颗粒：和门板同一套砂面，盘才和柜体是同一种料
    p.save()
    grain_clip = QPainterPath()
    grain_clip.addEllipse(center, radius - 1, radius - 1)
    p.setClipPath(grain_clip)
    p.setOpacity(0.55)
    grain_src = grain_tile(96, 31)
    p.drawTiledPixmap(
        QRect(center.x() - radius, center.y() - radius, radius * 2, radius * 2),
        grain_src)
    p.restore()

    # 盘面车削纹：横向细线，裁在圆内
    import random as _random
    rnd = _random.Random(13)
    p.save()
    clip = QPainterPath()
    clip.addEllipse(center, radius - 1, radius - 1)
    p.setClipPath(clip)
    y = center.y() - radius
    while y < center.y() + radius:
        p.setPen(QPen(QColor(255, 255, 255, rnd.randint(2, 4)), 1))
        p.drawLine(center.x() - radius, y, center.x() + radius, y)
        y += rnd.randint(8, 16)
    p.restore()

    # 同心研磨纹：2 圈交替明暗（最外圈贴着刻度会显得脏，去掉）
    for i, r in enumerate((0.72, 0.46)):
        rr = int(radius * r)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(96, 106, 118, 52 if i % 2 == 0 else 30), 2))
        p.drawEllipse(center, rr, rr)

    # 外圈刻度：24 格，12 点方向加长
    import math
    for k in range(24):
        ang = math.radians(k * 15 - 90)
        outer = radius - 7
        inner = outer - (28 if k % 6 == 0 else 16)
        x1 = center.x() + outer * math.cos(ang)
        y1 = center.y() + outer * math.sin(ang)
        x2 = center.x() + inner * math.cos(ang)
        y2 = center.y() + inner * math.sin(ang)
        lit = C_GLOW_RED if alert else C_GLOW
        # 每根刻度都是一根灯管：主刻度亮，次刻度压暗但同样发光
        if k % 6 == 0:
            paint_glow_line(p, x1, y1, x2, y2, lit, width=3, spread=10)
        else:
            dim = QColor(lit)
            dim.setAlpha(150)
            paint_glow_line(p, x1, y1, x2, y2, dim, width=2, spread=6)

    # 外沿高光 + 内沿暗影（3px，让盘有厚度）
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#6C7480"), 3))
    p.drawArc(center.x() - radius, center.y() - radius, radius * 2, radius * 2,
              45 * 16, 135 * 16)
    p.setPen(QPen(C_EDGE_LO, 3))
    p.drawArc(center.x() - radius, center.y() - radius, radius * 2, radius * 2,
              225 * 16, 135 * 16)

    # 通电指示：12 点一颗荧光绿 LED + 盘缘一道绿映光
    paint_glow_dot(p, center.x(), center.y() - radius + 26, r=3,
                   color=C_GLOW_RED if alert else C_GLOW, spread=11)
    p.setBrush(Qt.BrushStyle.NoBrush)
    # 盘缘映光分三层：宽淡光 → 中间层 → 亮芯，才有真灯管的光衰
    for w, a in ((9, 20), (4, 48), (1, 165)):
        arc_col = QColor(C_GLOW_RED if alert else C_GLOW)
        arc_col.setAlpha(a)
        p.setPen(QPen(arc_col, w))
        p.drawArc(center.x() - radius + 4, center.y() - radius + 4,
                  (radius - 4) * 2, (radius - 4) * 2, 64 * 16, 52 * 16)
    p.restore()


_GRAIN: dict = {}


def grain_tile(size: int = 112, seed: int = 31) -> QPixmap:
    """磨砂颗粒：随机散点、随机透明度的 1px 砂粒，四向可平铺。

    纯随机颗粒没有方向，看上去才是"材质"，不会读成一排排竖线。
    """
    key = (size, seed)
    hit = _GRAIN.get(key)
    if hit is not None:
        return hit
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    qp = QPainter(pm)
    qp.setPen(Qt.PenStyle.NoPen)
    rnd = random.Random(seed)
    for _ in range(size * size // 2):
        x = rnd.randrange(size)
        y = rnd.randrange(size)
        a = rnd.choice((7, 9, 11, 14, 17, 21, 26))
        # 绝大多数是提亮砂粒，少量压暗颗粒，砂面才有起伏
        if rnd.random() < 0.28:
            qp.setBrush(QColor(0, 0, 0, a + 6))
        else:
            qp.setBrush(QColor(158, 172, 192, a))
        qp.drawRect(x, y, 1, 1)
    # 少量 2px 大颗粒，避免整块面过于均匀
    for _ in range(size * size // 220):
        x, y = rnd.randrange(size), rnd.randrange(size)
        qp.setBrush(QColor(150, 164, 184, rnd.choice((10, 15))))
        qp.drawRect(x, y, 2, 1)
    qp.end()
    _GRAIN[key] = pm
    return pm


# --------------------------------------------------------------------------
# 材质：门板（整块面板 + 厚度 + 四角铆钉）
# --------------------------------------------------------------------------
def paint_door(p: QPainter, rect: QRect, radius: int = 4) -> None:
    """一整块保险柜门板。所有交互元素都长在这块板上，不是飘在黑底上。"""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # 门板投影：最贴近的一层压重，做成"板子压在背板上"的接触阴影
    p.setPen(Qt.PenStyle.NoPen)
    for dy, alpha in ((14, 44), (8, 74), (3, 108)):
        p.setBrush(QColor(0, 0, 0, alpha))
        p.drawRoundedRect(rect.adjusted(-3, dy, 3, dy + 2), radius + 3, radius + 3)

    # 面板本体（凸起）
    paint_panel(p, rect, radius=radius, base_hex="#1B1E23", inset=False)

    # 板厚倒角：外缘一道亮、紧贴一道暗 —— 铣出来的双层边
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#79828E"), 2))
    p.drawRoundedRect(rect.adjusted(1, 1, -2, -2), radius, radius)
    p.setPen(QPen(QColor("#080A0C"), 1))
    p.drawRoundedRect(rect.adjusted(0, 0, -1, -1), radius, radius)

    # 左上主光源：门板左上角一片极淡入射光，让"光从左上打来"成立
    left_light = QRadialGradient(rect.left() + 30, rect.top() - 40,
                                 rect.width() * 1.05)
    left_light.setColorAt(0.0, QColor(158, 178, 202, 30))
    left_light.setColorAt(0.42, QColor(120, 140, 165, 9))
    left_light.setColorAt(1.0, QColor(0, 0, 0, 0))

    # 内侧接触阴影：板面四周被折边挡光，越靠边越暗
    ao = 24
    door_clip_ao = QPainterPath()
    door_clip_ao.addRoundedRect(QRect(rect.left() + 1, rect.top() + 1,
                                      rect.width() - 2, rect.height() - 2),
                                radius, radius)
    p.save()
    p.setClipPath(door_clip_ao)
    p.setPen(Qt.PenStyle.NoPen)
    edges = (
        (rect.left(), rect.top(), rect.width(), ao, "top"),
        (rect.left(), rect.bottom() - ao, rect.width(), ao, "bottom"),
        (rect.left(), rect.top(), ao, rect.height(), "left"),
        (rect.right() - ao, rect.top(), ao, rect.height(), "right"),
    )
    for x, y, w, h, side in edges:
        if side == "top":
            g = QLinearGradient(0, y, 0, y + h)
        elif side == "bottom":
            g = QLinearGradient(0, y + h, 0, y)
        elif side == "left":
            g = QLinearGradient(x, 0, x + w, 0)
        else:
            g = QLinearGradient(x + w, 0, x, 0)
        g.setColorAt(0.0, QColor(0, 0, 0, 132))
        g.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setBrush(QBrush(g))
        p.drawRect(QRect(x, y, w, h))
    p.restore()

    # 左上主光叠在 AO 之上：光进了门板，才不是一张均匀的灰卡纸
    p.save()
    p.setClipPath(door_clip_ao)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(left_light))
    p.drawRect(rect)
    p.restore()

    # 磨砂颗粒：均匀砂面，不朝任何方向，比拉丝更像铸出来的实心板
    p.save()
    p.setClipPath(door_clip_ao)
    p.setOpacity(1.0)
    p.setOpacity(0.55)
    p.drawTiledPixmap(rect, grain_tile(96, 31))
    p.restore()

    # 真实旧化：细划痕、指纹、灰尘，只压一点点，多了就显脏
    try:
        import ui_tex

        door_clip = QPainterPath()
        door_clip.addRoundedRect(rect, radius, radius)
        ui_tex.overlay(p, rect, "wear", opacity=0.32, contrast=0.6, clip=door_clip)
    except Exception:
        pass

    # 内圈压一道凹边，做出板材厚度
    inner = rect.adjusted(10, 10, -10, -10)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(C_EDGE_LO, 2))
    p.drawRoundedRect(inner, 2, 2)
    p.setPen(QPen(QColor("#333840"), 1))
    p.drawRoundedRect(inner.adjusted(1, 1, -1, -1), 2, 2)

    # 面板拼缝：上下各一道细凹槽，把一大块平面切成三段，不然像一块塑料板
    for yy in (rect.top() + 36, rect.bottom() - 46):
        p.setPen(QPen(QColor("#070909"), 2))
        p.drawLine(rect.left() + 14, yy, rect.right() - 14, yy)
        p.setPen(QPen(QColor(84, 94, 106, 130), 1))
        p.drawLine(rect.left() + 14, yy + 2, rect.right() - 14, yy + 2)

    # 四角铆钉
    for pt in (
        inner.topLeft() + QPoint(18, 18),
        inner.topRight() + QPoint(-18, 18),
        inner.bottomLeft() + QPoint(18, -18),
        inner.bottomRight() + QPoint(-18, -18),
    ):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 140))
        p.drawEllipse(pt + QPoint(0, 1), 6, 6)
        p.setBrush(QColor("#414852"))
        p.drawEllipse(pt, 6, 6)
        p.setBrush(QColor("#23272D"))
        p.drawEllipse(pt, 3, 3)
    p.restore()


# --------------------------------------------------------------------------
# 材质：小仪表（规格 §3.1 底部仪表区）
# --------------------------------------------------------------------------
def paint_gauge(p: QPainter, rect: QRect, label: str, value: str,
                value_color: QColor = C_TEXT) -> None:
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # 表底：内凹小槽
    p.fillRect(rect, C_DEEP)
    paint_inset(p, rect, radius=2)

    # 标签
    p.setFont(font_ui(14, 500))
    p.setPen(C_TEXT_DIM)
    p.drawText(rect.adjusted(10, 8, -10, 0),
               Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, label)

    # 数值（等宽加粗，仪表读数要一眼读到）
    p.setFont(font_num(20, 700))
    p.setPen(value_color)
    p.drawText(rect.adjusted(10, 0, -10, -22),
               Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
               value)

    # 底部刻度条：让空表也有仪表味
    # 刻度抬高 2px 离开面板内阴影，两端留白收到 12（和上方标签的居中口径一致）；
    # 主刻度（0/5/10）更高更亮，副刻度压暗，读起来是刻度不是边框毛刺。
    bar_y = rect.bottom() - 14
    span = max(8, rect.width() - 24)
    x0 = rect.left() + 12
    p.setPen(QPen(QColor("#3A404A"), 1))
    p.drawLine(x0, bar_y, x0 + span, bar_y)
    for i in range(11):
        x = x0 + int(span * i / 10)
        major = i % 5 == 0
        p.setPen(QPen(QColor("#59626D" if major else "#454C56"),
                      2 if major else 1))
        p.drawLine(x, bar_y, x, bar_y - (9 if major else 5))

    p.restore()

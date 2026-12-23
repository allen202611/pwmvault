"""设置面板：使用习惯 / 证件与照片 / 巧手联动 / 给 AI 用 / 入口。

观感沿用保险柜同一套（遮罩 + 面板 + 凹槽 + 荧光绿主键），全部 QPainter 自绘。

本版重排要点（2026-12-23，0.7.18）：
- 字号整体放大：行标题 17px、行说明 14px、分组标题 18px、入口标题 17px；
- 行与行之间按「固定行高 + 段内留白」排，绝不压字、绝不两行相交；
- 内容高于面板时纵向滚动（滚轮 / ↑↓ / PgUp PgDn / 拖右侧细条），
  「取消 / 保存」固定在页脚，不再跟着内容高度上抬；
- 「支持作者」从入口网格里拿出来，单独做成一条暖色按钮，钉在页脚上方，
  和其它入口、和取消/保存都不是一个视觉族。

坐标约定：_rows 里的 rect 用「内容坐标」——x 与面板同层（绝对），y 从内容
原点（VIEW.top()）算起；paintEvent 里整体上移 _scroll，hit() 里把鼠标点加回
_scroll 再做比对，页脚与支持作者条始终用屏幕坐标。
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import (QColor, QFontMetrics, QLinearGradient, QPainter,
                           QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import QWidget

from ui_theme import (
    C_EDGE_LO,
    C_GLOW,
    C_LABEL,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    C_WARN,
    L_AUX,
    L_TITLE,
    brushed_metal,
    font_num,
    font_px,
    font_ui,
    paint_bevel,
    paint_btn,
    paint_inset,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

W, H = 760, 1340

# 0.7.19：不再是一张悬在底图上的卡片，而是整页铺满——
# 页头 0..56 沿用列表页那一条（保持跨页节奏），56 往下到窗口底部全部是本页，
# 左右各只留 24 的正文留白（和列表页 DOOR 的内边距同一个数），
# 滚动条贴到窗口右边缘，底图纹理一直铺到四边。
HEADER_H = 56
BODY = QRect(0, HEADER_H, W, H - HEADER_H)

PAD = 24
CONTENT_L = PAD                          # 24
CONTENT_R = W - PAD                      # 736
CONTENT_W = CONTENT_R - CONTENT_L        # 712

SCROLLBAR = QRect(W - 10, 0, 4, 0)       # 只定 x/宽，y/高在 VIEW 定了以后算

# 兼容旧名：老代码和测试会读 settings.PANEL。0.7.19 起本页铺满，PANEL 就是整页 BODY。
PANEL = BODY

# 标题区：紧贴页头下方，标题 27、副标题 15
TITLE_Y = HEADER_H + 18
SUB_Y = TITLE_Y + 40
DIV_Y = HEADER_H + 84

# 滚动视口：标题区之下、支持作者条之上。底部预留「1px 双线 + 16px 间距」，
# 橙条与内容之间不再压线、不重叠。
FOOTER_H = 54
FOOTER_GAP = 14
SUPPORT_H = 46
SUPPORT_TOP_GAP = 25        # 视口底 → 分隔线 8px，线 1px，再 16px 到橙条
VIEW = QRect(CONTENT_L, HEADER_H + 96, CONTENT_W,
             H - 20 - FOOTER_H - FOOTER_GAP - SUPPORT_H - SUPPORT_TOP_GAP
             - (HEADER_H + 96))

# 「支持作者」独立暖色条：钉在页脚上方，不属于入口网格
SUPPORT = QRect(CONTENT_L, VIEW.bottom() + SUPPORT_TOP_GAP, CONTENT_W, SUPPORT_H)
SUPPORT_PILL = QRect(SUPPORT.right() - 122, SUPPORT.top() + 9, 110, 28)

# 页脚（固定，贴窗口底部 20）
CANCEL_BTN = QRect(CONTENT_L, H - 20 - FOOTER_H, 190, FOOTER_H)
OK_BTN = QRect(CANCEL_BTN.right() + 16, CANCEL_BTN.top(),
               CONTENT_R - CANCEL_BTN.right() - 16, FOOTER_H)

SCROLLBAR = QRect(W - 10, VIEW.top(), 4, VIEW.height())

# 行高（含行间留白）——字号阶梯 15/17/20/23/27 下的实测行高
H_TITLE = 44
H_STEP = 62      # 步进器 / 选择器
H_TOG = 58       # 开关
H_PATH = 50      # 镜像目录
H_MINI = 52      # 小按钮动作行
H_ENTRY = 62     # 入口行（可点板 48 + 14 缝）
H_SEP = 26       # 分组分隔

SWITCH_W, SWITCH_H = 48, 26

# 本页专用色（不改全局色板，避免牵动其它屏）
C_SUB = QColor("#9AA3AC")        # 行说明 / 入口说明（对 #1A1D22 约 6.6:1）
C_DIV = QColor("#2A2F36")        # 分组分隔线
C_SLAB = QColor("#20242A")       # 入口行常态底
C_SLAB_HOT = QColor("#262C33")   # 入口行悬停底
C_SLAB_EDGE_HI = QColor("#30363E")
C_GLOW_DEEP = QColor("#1E3A2C")  # 开关打开轨道
C_GLOW_EDGE = QColor("#2E5A44")

C_SUPPORT_BG = QColor("#2B221D")
C_SUPPORT_BG_HOT = QColor("#332821")
C_SUPPORT_EDGE = QColor("#6B4A36")
C_SUPPORT_TOP = QColor("#7A563E")
C_SUPPORT_TITLE = QColor("#FFB26B")
C_SUPPORT_SUB = QColor("#C99B73")
C_SUPPORT_GLOW = QColor("#FF9E57")
C_SUPPORT_PILL = QColor("#3A2C22")

# (key, 标题, 说明, 可选值, 单位) —— 既有 6 个 key 与选项数组保持不变
ROWS = [
    ("language", "界面语言", "切换后立即生效，重启也记得", ["中文", "English"], ""),
    ("autolockMinutes", "自动锁定", "这么久没操作就回锁屏", [1, 3, 5, 10, 15, 30, 60], "分钟"),
    ("clipboardSeconds", "剪贴板清除", "复制密码后自动清空", [10, 15, 30, 60, 120], "秒"),
    ("genLength", "生成密码长度", "编辑页点「生成」时给几位", [12, 16, 20, 24, 32], "位"),
    ("autostart", "开机自启", "登录 Windows 后自动启动", [False, True], ""),
    ("hotkey", "锁定快捷键", "任何程序里按 Ctrl+Alt+P 回锁屏", [False, True], ""),
]

# 证件集可选值：(值, 显示名)
IDSET_OPTS = [
    ("auto", "跟随语言"),
    ("cn", "中国大陆"),
    ("tw", "台湾地区"),
    ("intl", "国际"),
]

# 入口：(信号名, 标题, 说明；None 表示说明动态生成)
# 「支持作者」已从这里移出，单独做 SUPPORT 暖色条（见文件头说明）。
ENTRIES = [
    ("master", "主密码", "改完旧密码立刻失效"),
    ("recover", "救援码与提示", None),
    ("io", "导入导出", "导出加密备份，或从别的库合并"),
    ("trash", "回收站", None),
    ("audit", "安全检查", None),
    ("backup", "备份与恢复", None),
    ("lan", "局域网同步", None),
    ("files", "文件加密", "把任意文件单独加密封存"),
    ("quick", "快捷解锁", "人脸 / 指纹 / NFC 卡 / 手机验证器快速开门"),
]


class SettingsPanel(QWidget):
    saved = Signal(dict)
    cancelled = Signal()
    master = Signal()          # 点「主密码 · 修改」
    io = Signal()              # 点「导入导出 · 打开」
    trash = Signal()           # 点「回收站 · 打开」
    audit = Signal()           # 点「安全检查 · 打开」
    backup = Signal()          # 点「备份与恢复 · 打开」
    lan = Signal()             # 点「局域网同步 · 打开」
    support = Signal()         # 点「支持作者」条
    recover = Signal()         # 点「救援码与提示 · 打开」
    quick = Signal()           # 点「快捷解锁 · 打开」
    files = Signal()           # 点「文件加密 · 打开」
    mirror_pick = Signal()     # 点「选目录」
    mirror_open = Signal()     # 点「打开镜像目录」
    qiaoshou_link = Signal()   # 点「一键联动巧手」
    qiaoshou_unlink = Signal() # 点「解除联动」
    agent_setup = Signal()     # 点「一键接入 AI 客户端」

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._hover = None
        self._values: dict[str, object] = {}
        self._mirror_path = ""
        self._trash_count = 0
        self._audit_count = 0
        self._backup_count = 0
        self._trash_days = 0
        self._lan_state = ""
        self._link_state = ""
        self._link_busy = False
        self._link_tip = ""
        self._agent_state = ""
        self._agent_busy = False
        self._has_recovery = False
        self._hint = ""
        self._on_first_paint = None   # 首帧画完后回调（测打开耗时用）
        self._btn = BtnLayer()         # 按钮四态与点击闸门（0.7.20）

        self._scroll = 0
        self._content_h = 0
        self._scroll_drag = -1      # 拖动滚动条时记下的抓点 y（-1 表示没在拖）

        # 页脚按钮对外仍按实例属性暴露（老代码/测试会读 panel.CANCEL_BTN）
        self.CANCEL_BTN = QRect(CANCEL_BTN)
        self.OK_BTN = QRect(OK_BTN)

        # 既有 6 个步进器的初值
        for key, _t, _d, options, _u in ROWS:
            self._values[key] = options[0]
        # 新增项初值（默认值在 load() 里按偏好兜底）
        self._values["idSet"] = "auto"
        self._values["listThumbs"] = False
        self._values["keepPhotoOriginal"] = False
        self._values["mirrorEnabled"] = True
        self._values["agentEnabled"] = False
        self._values["agentAllowPlain"] = False

        self._rows: list[dict] = []
        self._build_rows()

        # 兼容旧代码引用的命中标尺（内容坐标）
        self._entry_rects: dict[str, QRect] = {}
        for r in self._rows:
            if r["kind"] == "entry":
                self._entry_rects[r["action"]] = r["rect"]
        self.MASTER_BTN = self._entry_rects["master"]
        self.RECOVER_BTN = self._entry_rects["recover"]
        self.IO_BTN = self._entry_rects["io"]
        self.TRASH_BTN = self._entry_rects["trash"]
        self.AUDIT_BTN = self._entry_rects["audit"]
        self.BACKUP_BTN = self._entry_rects["backup"]
        self.LAN_BTN = self._entry_rects["lan"]
        self.QUICK_BTN = self._entry_rects["quick"]
        self.FILES_BTN = self._entry_rects["files"]
        self.SUPPORT_BTN = QRect(SUPPORT)     # 屏幕坐标

    # ------------------------------------------------------------ 布局计算
    def _build_rows(self) -> None:
        y = 2

        def add_title(text: str) -> None:
            nonlocal y
            self._rows.append({"kind": "title", "rect": QRect(CONTENT_L, y, CONTENT_W, H_TITLE),
                               "text": text})
            y += H_TITLE

        def add_sep() -> None:
            nonlocal y
            self._rows.append({"kind": "sep", "rect": QRect(CONTENT_L, y, CONTENT_W, 1)})
            y += H_SEP

        def slot(y0: int) -> tuple[QRect, QRect, QRect]:
            """步进器 / 选择器的三段槽：− 值 ＋，总宽 220，靠右。"""
            left = CONTENT_R - 220
            prev = QRect(left, y0 + 8, 56, 40)
            value = QRect(left + 56, y0 + 8, 108, 40)
            nxt = QRect(left + 164, y0 + 8, 56, 40)
            return prev, value, nxt

        # 【一、使用习惯】6 个步进器
        add_title("一、使用习惯")
        for key, title, desc, options, unit in ROWS:
            row = QRect(CONTENT_L, y, CONTENT_W, H_STEP)
            prev, value, nxt = slot(y)
            self._rows.append({"kind": "step", "rect": row, "key": key,
                               "title": title, "desc": desc, "options": options,
                               "unit": unit, "prev": prev, "value": value, "next": nxt,
                               "label": QRect(CONTENT_L + 2, y + 6, 330, 24)})
            y += H_STEP
        add_sep()

        # 【二、证件与照片】1 个选择器 + 2 个开关
        add_title("二、证件与照片")
        row = QRect(CONTENT_L, y, CONTENT_W, H_STEP)
        prev, value, nxt = slot(y)
        self._rows.append({"kind": "selector", "rect": row, "key": "idSet",
                           "title": "证件集", "desc": "证件号码与证件样式按地区匹配",
                           "options": [v for v, _l in IDSET_OPTS],
                           "labels": [l for _v, l in IDSET_OPTS],
                           "prev": prev, "value": value, "next": nxt,
                           "label": QRect(CONTENT_L + 2, y + 6, 330, 24)})
        y += H_STEP

        for key, title, desc in (
            ("listThumbs", "列表显示缩略图", "关掉更省内存，列表只剩文字"),
            ("keepPhotoOriginal", "照片保留原图", "关：只存压缩版，库更小"),
        ):
            row = QRect(CONTENT_L, y, CONTENT_W, H_TOG)
            sw = QRect(CONTENT_R - SWITCH_W, y + 14, SWITCH_W, SWITCH_H)
            self._rows.append({"kind": "toggle", "rect": row, "key": key,
                               "title": title, "desc": desc, "switch": sw})
            y += H_TOG
        add_sep()

        # 【三、跟巧手联动】1 个开关 + 目录行 + 动作行
        add_title("三、跟巧手联动")
        row = QRect(CONTENT_L, y, CONTENT_W, H_TOG)
        sw = QRect(CONTENT_R - SWITCH_W, y + 14, SWITCH_W, SWITCH_H)
        self._rows.append({"kind": "toggle", "rect": row, "key": "mirrorEnabled",
                           "title": "自动导出给巧手",
                           "desc": "库里每次保存后，把 .pvault 直拷一份给巧手读",
                           "switch": sw})
        y += H_TOG

        row = QRect(CONTENT_L, y, CONTENT_W, H_PATH)
        btn = QRect(CONTENT_R - 110, y + 5, 110, 36)
        self._rows.append({"kind": "path", "rect": row, "action": "mirror_pick",
                           "title": "当前目录", "btn": btn})
        y += H_PATH

        row = QRect(CONTENT_L, y, CONTENT_W, H_MINI)
        btn = QRect(CONTENT_L, y + 2, 156, 40)
        open_btn = QRect(CONTENT_R - 190, y + 2, 96, 40)
        undo = QRect(CONTENT_R - 88, y + 2, 88, 40)
        self._rows.append({"kind": "mini", "rect": row, "action": "qiaoshou_link",
                           "title": "一键联动巧手", "btn": btn,
                           "btn2": open_btn, "undo": undo})
        y += H_MINI
        add_sep()

        # 【四、给 AI 用】两个开关各占一整行 + 一键接入
        add_title("四、给 AI 用")
        for key, title, desc in (
            ("agentEnabled", "允许 AI 调用", "本机桥：MCP / HTTP / 命令行"),
            ("agentAllowPlain", "允许读密码", "关掉后 AI 只拿得到条目名"),
        ):
            row = QRect(CONTENT_L, y, CONTENT_W, H_TOG)
            sw = QRect(CONTENT_R - SWITCH_W, y + 14, SWITCH_W, SWITCH_H)
            self._rows.append({"kind": "toggle", "rect": row, "key": key,
                               "title": title, "desc": desc, "switch": sw})
            y += H_TOG

        row = QRect(CONTENT_L, y, CONTENT_W, H_MINI)
        btn = QRect(CONTENT_L, y + 2, 196, 40)
        self._rows.append({"kind": "mini", "rect": row, "action": "agent_setup",
                           "title": "一键接入 AI 客户端", "btn": btn})
        y += H_MINI
        add_sep()

        # 【五、入口】9 行全宽导航行（标题 + 说明 + ›），不挤字、不截断
        add_title("五、入口")
        for action, title, desc in ENTRIES:
            slab = QRect(CONTENT_L, y + 3, CONTENT_W, 48)
            self._rows.append({"kind": "entry", "rect": slab, "action": action,
                               "title": title, "desc": desc})
            y += H_ENTRY

        self._content_h = y + 6
        self._max_scroll = max(0, self._content_h - VIEW.height())

    # ------------------------------------------------------------ 滚动
    def max_scroll(self) -> int:
        return int(self._max_scroll)

    def scroll_offset(self) -> int:
        return int(self._scroll)

    def set_scroll(self, value: int) -> None:
        self._scroll = max(0, min(self.max_scroll(), int(value)))
        self.update()

    def scroll_by(self, delta: int) -> None:
        self.set_scroll(self._scroll + int(delta))

    def ensure_visible(self, rect: QRect) -> None:
        """把内容坐标里的某一行滚进视口（键盘/测试用）。"""
        top, bottom = rect.top(), rect.bottom()
        if top < self._scroll:
            self.set_scroll(top - 8)
        elif bottom > self._scroll + VIEW.height():
            self.set_scroll(bottom - VIEW.height() + 8)

    # ---------------------------------------------------------------- 数据
    def load(self, settings: dict, autostart: bool = False,
             recovery: bool = False, mirror_path: str = "",
             mirror_on: bool | None = None) -> None:
        s = settings or {}
        self._has_recovery = bool(recovery)
        try:
            import i18n

            self._hint = str(i18n.get_pref("hint", "") or "")
        except Exception:
            self._hint = ""
        try:
            import i18n

            self._values["language"] = "English" if i18n.get_lang() == "en" else "中文"
        except Exception:
            self._values["language"] = "中文"
        self._values["autolockMinutes"] = self._pick("autolockMinutes",
                                                     int(s.get("autolockMinutes") or 5))
        self._values["clipboardSeconds"] = self._pick("clipboardSeconds",
                                                      int(s.get("clipboardSeconds") or 30))
        self._values["autostart"] = bool(autostart)
        self._values["genLength"] = self._pick("genLength",
                                               int(s.get("genLength") or 20))
        self._values["hotkey"] = bool(s.get("hotkey"))

        # 新增项：库里存过就用库里的，否则按偏好兜底（mirrorEnabled 缺省为 True）
        try:
            import i18n

            self._values["idSet"] = self._pick_sel(
                "idSet", s.get("idSet") or i18n.get_pref("idSet", "auto"))
            self._values["listThumbs"] = bool(
                s.get("listThumbs", i18n.get_pref("listThumbs", False)))
            self._values["keepPhotoOriginal"] = bool(
                s.get("keepPhotoOriginal", i18n.get_pref("photoKeepOriginal", False)))
            mirror_want = mirror_on if mirror_on is not None else s.get(
                "mirrorEnabled", i18n.get_pref("mirrorEnabled", True))
            self._values["mirrorEnabled"] = bool(mirror_want)
        except Exception:
            self._values.setdefault("idSet", "auto")
            self._values.setdefault("listThumbs", False)
            self._values.setdefault("keepPhotoOriginal", False)
            self._values.setdefault("mirrorEnabled", True)

        self._mirror_path = str(mirror_path or s.get("mirrorPath") or "")
        self.update()

    def set_mirror_path(self, path: str) -> None:
        """主控在选完目录后刷新显示。"""
        self._mirror_path = str(path or "")
        self.update()

    def set_link_state(self, text: str) -> None:
        """主控把「探到没 / 联没联」一句话喂进来。"""
        self._link_state = str(text or "")
        self.update()

    def set_link_busy(self, busy: bool) -> None:
        self._link_busy = bool(busy)
        self.update()

    def set_link_tip(self, text: str) -> None:
        """悬停提示：路径 / 怎么找到的 / 封包是否有效。只在停在联动那行时弹。"""
        self._link_tip = str(text or "")

    def set_agent_state(self, text: str, busy: bool = False) -> None:
        """「给 AI 用」那行的状态：接入了几个客户端 / 还没开。"""
        self._agent_state = str(text or "")
        self._agent_busy = bool(busy)
        self.update()

    def set_agent_cfg(self, enabled: bool, allow_plain: bool) -> None:
        """主控从 agent.json 读到的真实开关，覆盖进面板（保存前也显示对）。"""
        self._values["agentEnabled"] = bool(enabled)
        self._values["agentAllowPlain"] = bool(allow_plain)
        self.update()

    def _pick(self, key: str, want: int) -> int:
        opts = next(r["options"] for r in self._rows
                    if r["kind"] == "step" and r["key"] == key)
        return want if want in opts else min(opts, key=lambda v: abs(v - want))

    def _pick_sel(self, key: str, want: str) -> str:
        opts = next(r["options"] for r in self._rows
                    if r["kind"] == "selector" and r["key"] == key)
        return want if want in opts else opts[0]

    def result(self) -> dict:
        return dict(self._values)

    def _shift(self, key: str, delta: int) -> None:
        rec = next((r for r in self._rows
                    if r["kind"] in ("step", "selector") and r["key"] == key), None)
        if rec is None:
            return
        opts = rec["options"]
        try:
            i = opts.index(self._values[key])
        except ValueError:
            i = 0
        if rec["kind"] == "selector":
            # 证件集四值循环切换
            self._values[key] = opts[(i + delta) % len(opts)]
        else:
            self._values[key] = opts[max(0, min(len(opts) - 1, i + delta))]
        self.update()

    def _toggle(self, key: str) -> None:
        self._values[key] = not self._values[key]
        self.update()

    def _label(self, key: str) -> str:
        v = self._values[key]
        rec = next((r for r in self._rows
                    if r["kind"] in ("step", "selector") and r["key"] == key), None)
        if rec is None:
            return str(v)
        if rec["kind"] == "selector":
            return rec["labels"][rec["options"].index(v)]
        if key in ("autostart", "hotkey"):
            return "开" if v else "关"
        unit = rec.get("unit", "")
        try:
            import i18n

            if i18n.is_en():
                unit = {"分钟": "min", "秒": "s", "位": ""}.get(unit, unit)
        except Exception:
            pass
        return f"{v} {unit}".strip() if unit else str(v)

    # ------------------------------------------------------------ 状态文案
    def _entry_desc(self, action: str) -> str:
        if action == "recover":
            desc = "主密码忘了的退路" if self._has_recovery else "还没设救援码 · 忘了就打不开"
            if str(self._hint or "").strip():
                desc += " · 已有提示"
            return desc
        if action == "trash":
            cc = int(self._trash_count or 0)
            days = int(self._trash_days or 0)
            tail = f"，超 {days} 天自动清" if days else ""
            return ("删掉的先存这儿，能恢复" if not cc
                    else f"删掉的先存这儿，共 {cc} 条") + tail
        if action == "audit":
            ac = int(self._audit_count or 0)
            return ("弱密码、重复、到期、一年没改都会列出来" if not ac
                    else f"弱密码、重复、到期、一年没改：{ac} 条待处理")
        if action == "backup":
            bc = int(self._backup_count or 0)
            return ("按次、按天、按周一共 0 份" if not bc
                    else f"按次、按天、按周一共 {bc} 份，能挑一份恢复")
        if action == "lan":
            return self._lan_state or "同一个路由器里的机器，配对码对上就能互传"
        rec = next((r for r in self._rows if r["kind"] == "entry"
                    and r["action"] == action), None)
        return rec["desc"] if rec else ""

    # ---------------------------------------------------------------- 计数
    def set_trash_count(self, n: int) -> None:
        self._trash_count = int(n or 0)
        self.update()

    def set_audit_count(self, n: int) -> None:
        self._audit_count = int(n or 0)
        self.update()

    def set_backup_count(self, n: int) -> None:
        self._backup_count = int(n or 0)
        self.update()

    def set_trash_policy(self, days: int) -> None:
        """回收站的自清理天数，只影响说明文字。"""
        self._trash_days = int(days or 0)
        self.update()

    def set_lan_state(self, text: str) -> None:
        self._lan_state = str(text or "")
        self.update()

    # ---------------------------------------------------------------- 按钮层
    def _register_buttons(self) -> None:
        """把按钮矩形登记进统一按钮层；内容坐标随滚动偏移换算成屏幕坐标。"""
        self._btn.clear()
        self._btn.add("cancel", QRect(self.CANCEL_BTN))
        self._btn.add("ok", QRect(self.OK_BTN))
        oy = VIEW.top() - self._scroll
        for r in self._rows:
            kind = r["kind"]
            if kind in ("step", "selector"):
                opts = r["options"]
                val = self._values[r["key"]]
                idx = opts.index(val) if val in opts else 0
                # 选择器循环切换，两头都可点；步进器到边界时对侧键进禁用态
                prev_on = True if kind == "selector" else idx > 0
                next_on = True if kind == "selector" else idx < len(opts) - 1
                self._btn.add(f"{r['key']}:prev", r["prev"].translated(0, oy),
                              enabled=prev_on)
                self._btn.add(f"{r['key']}:next", r["next"].translated(0, oy),
                              enabled=next_on)
            elif kind == "path":
                self._btn.add("mirror_pick", r["btn"].translated(0, oy))
            elif kind == "mini":
                act = r.get("action") or ""
                locked = ((act == "qiaoshou_link" and self._link_busy)
                          or (act == "agent_setup" and self._agent_busy))
                self._btn.add(act, r["btn"].translated(0, oy), enabled=not locked)
                if r.get("btn2") is not None:
                    self._btn.add("mirror_open", r["btn2"].translated(0, oy))
                if r.get("undo") is not None:
                    self._btn.add("qiaoshou_unlink", r["undo"].translated(0, oy))

    # ---------------------------------------------------------------- 命中
    def _thumb_rect(self) -> QRect | None:
        """滚动条滑块（屏幕坐标）；内容不满一屏时返回 None。"""
        if self._max_scroll <= 0:
            return None
        track = QRect(SCROLLBAR.left(), SCROLLBAR.top(), SCROLLBAR.width(),
                      SCROLLBAR.height())
        h = max(36, int(track.height() * VIEW.height() / max(1, self._content_h)))
        top = track.top() + int((track.height() - h) * self._scroll / self._max_scroll)
        return QRect(track.left(), top, track.width(), h)

    def hit(self, p) -> str | None:
        # 页脚与支持作者条用屏幕坐标，永远在最上层
        if self.CANCEL_BTN.contains(p):
            return "cancel"
        if self.OK_BTN.contains(p):
            return "ok"
        if SUPPORT.contains(p):
            return "support"
        if not VIEW.contains(p):
            return None
        q = QPoint(p.x(), p.y() - VIEW.top() + self._scroll)
        for r in self._rows:
            kind = r["kind"]
            if kind in ("step", "selector"):
                if r["prev"].contains(q):
                    return f"{r['key']}:prev"
                if r["next"].contains(q):
                    return f"{r['key']}:next"
                if r["value"].contains(q):
                    return f"{r['key']}:value"
            elif kind == "toggle":
                if r["rect"].contains(q):
                    return f"{r['key']}:toggle"
            elif kind in ("path", "mini", "entry"):
                undo = r.get("undo")
                if undo is not None and undo.contains(q):
                    return "qiaoshou_unlink"
                b2 = r.get("btn2")
                if b2 is not None and b2.contains(q):
                    return "mirror_open"
                rect = r.get("btn") or r["rect"]
                if rect.contains(q):
                    return r["action"]
        return None

    # 兼容旧调用名
    def _hits(self, p) -> str | None:
        return self.hit(p)

    # ---------------------------------------------------------------- 事件
    def mousePressEvent(self, e) -> None:
        p = e.position().toPoint()
        thumb = self._thumb_rect()
        if thumb is not None and thumb.adjusted(-6, 0, 6, 0).contains(p):
            self._scroll_drag = p.y() - thumb.top()
            return
        self._register_buttons()
        # 唯一闸门：禁用的键在这里就被吃掉，下面的分支一律只有启用态能走到
        key = self._btn.press(p)
        if key is not None:
            self._dispatch_button(key)
            return
        hit = self.hit(p)
        bkey = self._btn.hit(p)
        if bkey is not None and not self._btn.enabled(bkey):
            return      # 禁用键：结构上不放行动作
        if hit == "cancel":
            self.cancelled.emit()
            return
        if hit == "ok":
            self.saved.emit(self.result())
            return
        for sig_name in ("master", "recover", "io", "trash", "audit", "backup",
                         "lan", "support", "quick", "files", "mirror_pick",
                         "qiaoshou_link", "qiaoshou_unlink", "agent_setup",
                         "mirror_open"):
            if hit == sig_name:
                getattr(self, sig_name).emit()
                return
        if hit and hit.endswith(":prev"):
            self._shift(hit.split(":")[0], -1)
            return
        if hit and hit.endswith(":next"):
            self._shift(hit.split(":")[0], +1)
            return
        if hit and hit.endswith(":value"):
            self._shift(hit.split(":")[0], +1)
            return
        if hit and hit.endswith(":toggle"):
            self._toggle(hit.split(":")[0])
            return
        # 整页铺满后没有"面板外"可点了：只有点页头那条钢带才算退出
        if p.y() < HEADER_H:
            self.cancelled.emit()

    def _dispatch_button(self, key: str) -> None:
        if key == "cancel":
            self.cancelled.emit()
            return
        if key == "ok":
            self.saved.emit(self.result())
            return
        if key.endswith(":prev"):
            self._shift(key.split(":")[0], -1)
            return
        if key.endswith(":next"):
            self._shift(key.split(":")[0], +1)
            return
        if key in ("mirror_pick", "qiaoshou_link", "qiaoshou_unlink",
                   "agent_setup", "mirror_open"):
            getattr(self, key).emit()

    def mouseMoveEvent(self, e) -> None:
        p = e.position().toPoint()
        if self._scroll_drag >= 0 and self._max_scroll > 0:
            thumb = self._thumb_rect()
            if thumb is not None:
                track_h = VIEW.height() - thumb.height()
                if track_h > 0:
                    want = (p.y() - self._scroll_drag - VIEW.top()) * self._max_scroll / track_h
                    self.set_scroll(int(round(want)))
                    return
        self._register_buttons()
        self._btn.hot(p)
        hit = self.hit(p)
        if hit != self._hover:
            self._hover = hit
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit
                           else Qt.CursorShape.ArrowCursor)
            # 只有停在「一键联动」上才弹详细提示，别处不弹
            if hit in ("qiaoshou_link", "qiaoshou_unlink") and self._link_tip:
                self.setToolTip(self._link_tip)
            elif self.toolTip():
                self.setToolTip("")
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        self._scroll_drag = -1

    def wheelEvent(self, e) -> None:
        dy = e.angleDelta().y()
        step = e.angleDelta().y() or e.angleDelta().x()
        if self._max_scroll <= 0:
            return
        self.scroll_by(-int(dy / 120) * 96 if dy else -int(step / 120) * 96)
        e.accept()

    def keyPressEvent(self, e) -> None:
        k = e.key()
        page = VIEW.height() - 80
        if k == Qt.Key.Key_Escape:
            self.cancelled.emit()
        elif k == Qt.Key.Key_Down:
            self.scroll_by(64)
        elif k == Qt.Key.Key_Up:
            self.scroll_by(-64)
        elif k == Qt.Key.Key_PageDown:
            self.scroll_by(page)
        elif k == Qt.Key.Key_PageUp:
            self.scroll_by(-page)
        elif k == Qt.Key.Key_Home:
            self.set_scroll(0)
        elif k == Qt.Key.Key_End:
            self.set_scroll(self.max_scroll())

    # ---------------------------------------------------------------- 绘制
    def _paint_switch(self, p: QPainter, rect: QRect, on: bool) -> None:
        p.save()
        p.setPen(QPen(C_GLOW_EDGE if on else QColor("#171A1E"), 1))
        p.setBrush(C_GLOW_DEEP if on else QColor("#26292E"))
        p.drawRoundedRect(rect.adjusted(0, 0, -1, -1), rect.height() / 2, rect.height() / 2)
        knob_d = rect.height() - 8
        if on:
            knob = QRect(rect.right() - 4 - knob_d, rect.top() + 4, knob_d, knob_d)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(C_GLOW)
        else:
            knob = QRect(rect.left() + 4, rect.top() + 4, knob_d, knob_d)
            p.setPen(Qt.PenStyle.NoPen)
            # 关态键帽要压暗：这是"没通电"的状态，别跟亮着的开关抢注意力
            p.setBrush(QColor("#5E666F"))
        p.drawEllipse(knob)
        p.restore()

    @staticmethod
    def _step_icon(kind: str):
        """步进器 ± 矢量笔画：2px 圆头线，禁用态由 paint_btn 压暗上色。

        文字字形里的「−」是 1px 细短横，和「+」放在一起显得像禁用；
        改成等粗的矢量线，可用态与禁用态都走 paint_btn 的四态颜色。
        """
        def draw(p: QPainter, ir: QRect, col: QColor) -> None:
            p.save()
            p.setPen(QPen(col, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            cx, cy = ir.center().x(), ir.center().y()
            p.drawLine(ir.left() + 4, cy, ir.right() - 4, cy)
            if kind == "+":
                p.drawLine(cx, ir.top() + 4, cx, ir.bottom() - 4)
            p.restore()
        return draw

    def _paint_section_title(self, p: QPainter, r: dict) -> None:
        rect = r["rect"]
        # 左侧 3×16 竖条：在标题行内垂直居中；标题与竖条间距 10
        bar_x = rect.left()
        bar_top = rect.top() + (rect.height() - 16) // 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(C_GLOW_EDGE)
        p.drawRect(QRect(bar_x, bar_top, 3, 16))
        p.setBrush(C_GLOW)
        p.drawRect(QRect(bar_x, bar_top, 3, 4))
        p.setFont(font_px(18, 800))
        p.setPen(C_LABEL)
        p.drawText(QRect(bar_x + 3 + 10, rect.top(), rect.width() - 13, rect.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, r["text"])

    def _paint_entry(self, p: QPainter, r: dict) -> None:
        rect = r["rect"]
        hot = self._hover == r["action"]
        paint_panel(p, rect, radius=3,
                    base_hex="#262C33" if hot else "#20242A")
        if hot:
            p.setPen(QPen(C_SLAB_EDGE_HI, 1))
            p.drawLine(rect.left() + 3, rect.top(), rect.right() - 3, rect.top())
        p.setFont(font_px(17, 700))
        p.setPen(C_GLOW if hot else C_TEXT)
        p.drawText(QRect(rect.left() + 16, rect.top(), 186, rect.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, r["title"])
        desc = self._entry_desc(r["action"])
        if desc:
            f = font_px(13, 500)
            p.setFont(f)
            p.setPen(C_SUB)
            fm = QFontMetrics(f)
            x = rect.left() + 206
            avail = rect.right() - 40 - x
            p.drawText(QRect(x, rect.top(), max(0, avail), rect.height()),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(desc, Qt.TextElideMode.ElideRight, max(0, avail)))
        p.setFont(font_px(18, 700))
        p.setPen(C_GLOW if hot else QColor("#8A929B"))
        p.drawText(QRect(rect.right() - 34, rect.top(), 22, rect.height()),
                   Qt.AlignmentFlag.AlignCenter, "›")

    def _paint_support_bar(self, p: QPainter) -> None:
        """「支持作者」：暖色独立条，不属于入口网格，也不与取消/保存同族。"""
        rect = SUPPORT
        hot = self._hover == "support"
        glow = QRadialGradient(rect.left() + 20, rect.center().y(), 26)
        glow.setColorAt(0.0, QColor(255, 158, 87, 90 if hot else 60))
        glow.setColorAt(1.0, QColor(255, 158, 87, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawRect(rect.adjusted(-6, -6, 6, 6))

        p.setBrush(C_SUPPORT_BG_HOT if hot else C_SUPPORT_BG)
        p.setPen(QPen(C_SUPPORT_EDGE, 1))
        p.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 4, 4)
        p.setPen(QPen(C_SUPPORT_TOP, 1))
        p.drawLine(rect.left() + 5, rect.top(), rect.right() - 5, rect.top())

        # 左侧灯座 + 灯芯
        cy = rect.center().y()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 158, 87, 60))
        p.drawEllipse(QPoint(rect.left() + 18, cy), 11, 11)
        p.setBrush(C_SUPPORT_GLOW)
        p.drawEllipse(QPoint(rect.left() + 18, cy), 6, 6)
        p.setBrush(QColor("#FFE9D6"))
        p.drawEllipse(QPoint(rect.left() + 18, cy), 2, 2)

        p.setFont(font_px(17, 800))
        p.setPen(C_SUPPORT_TITLE)
        p.drawText(QRect(rect.left() + 38, rect.top() + 4, 96, rect.height() - 8),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "支持作者")
        p.setFont(font_px(13, 400))
        p.setPen(C_SUPPORT_SUB)
        p.drawText(QRect(rect.left() + 136, rect.top() + 4,
                         SUPPORT_PILL.left() - rect.left() - 148, rect.height() - 8),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "打赏不解锁任何功能，全功能永久免费")

        pill = SUPPORT_PILL
        p.setPen(QPen(C_SUPPORT_EDGE, 1))
        p.setBrush(QColor("#452F22") if hot else C_SUPPORT_PILL)
        p.drawRoundedRect(pill.adjusted(0, 0, -1, -1), pill.height() / 2, pill.height() / 2)
        p.setFont(font_px(14, 700))
        p.setPen(QColor("#FFC48A") if hot else C_SUPPORT_TITLE)
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, "打开捐赠页")

    def _bg_pix(self):
        """底图（拉丝金属 + 暗角 + 斜面）合成一张，缓起来复用。

        这段纯装饰、只跟尺寸有关，原来每次 paint 都重算，首帧白花十几毫秒。
        """
        key = (W, H - HEADER_H)
        cache = getattr(self, "_bg_cache", None)
        if cache is not None and cache[0] == key:
            return cache[1]
        h = H - HEADER_H
        pix = QPixmap(W, h)
        pix.fill(Qt.GlobalColor.transparent)
        pp = QPainter(pix)
        pp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pp.drawPixmap(0, 0, brushed_metal(W, h, "#1A1D22"))
        r = QRect(0, 0, W, h)
        paint_vignette(pp, r, strength=110)
        paint_bevel(pp, r, raised=False, radius=0)
        pp.end()
        self._bg_cache = (key, pix)
        return pix

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._register_buttons()

        # 本页从页头下沿（56）开始铺，页头那条钢带留给列表页画，
        # 两页共用同一条 56 线，切页时不会跳。
        body = QRect(0, HEADER_H, W, H - HEADER_H)
        p.drawPixmap(body.topLeft(), self._bg_pix())

        # 标题区（固定）
        p.setFont(font_px(L_TITLE, 800))
        p.setPen(C_TEXT)
        p.drawText(QRect(CONTENT_L, TITLE_Y, CONTENT_W, 34),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "设置")
        p.setFont(font_px(L_AUX, 400))
        p.setPen(C_SUB)
        p.drawText(QRect(CONTENT_L, SUB_Y, CONTENT_W, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "全部存在本机加密库里，不联网")

        # 标题区与内容区之间一道凹线：全应用统一的双线（暗线 + 上沿高光）
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(CONTENT_L, DIV_Y, CONTENT_R, DIV_Y)
        p.setPen(QPen(QColor("#2F353C"), 1))
        p.drawLine(CONTENT_L, DIV_Y + 1, CONTENT_R, DIV_Y + 1)

        # 内容区（滚动）
        p.save()
        p.setClipRect(VIEW)
        p.translate(0, VIEW.top() - self._scroll)
        for r in self._rows:
            kind = r["kind"]
            rect = r["rect"]

            if kind == "title":
                self._paint_section_title(p, r)
                continue

            if kind == "sep":
                p.setPen(QPen(C_DIV, 1))
                p.drawLine(rect.left(), rect.top(), rect.right(), rect.top())
                continue

            if kind in ("step", "selector"):
                p.setFont(font_px(17, 700))
                p.setPen(C_TEXT)
                p.drawText(QRect(rect.left() + 2, rect.top() + 6, 330, 24),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           r["title"])
                p.setFont(font_px(14, 500))
                p.setPen(C_SUB)
                p.drawText(QRect(rect.left() + 2, rect.top() + 30, 330, 20),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           r["desc"])

                paint_inset(p, QRect(r["prev"].left() - 4, rect.top() + 6, 228, 44),
                            depth=3, radius=3)
                for slot, slot_key, kind in ((r["prev"], "prev", "-"),
                                              (r["next"], "next", "+")):
                    paint_btn(p, slot, "",
                              state=self._btn.state(f"{r['key']}:{slot_key}"),
                              icon_draw=self._step_icon(kind),
                              font=font_px(20, 700), radius=2)

                p.setFont(font_px(17, 800))
                p.setPen(C_GLOW)
                p.drawText(r["value"], Qt.AlignmentFlag.AlignCenter,
                           self._label(r["key"]))
                continue

            if kind == "toggle":
                p.setFont(font_px(17, 700))
                p.setPen(C_TEXT)
                p.drawText(QRect(rect.left() + 2, rect.top() + 5,
                                 rect.width() - 72, 24),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           r["title"])
                if r["desc"]:
                    p.setFont(font_px(14, 500))
                    p.setPen(C_SUB)
                    p.drawText(QRect(rect.left() + 2, rect.top() + 29,
                                     rect.width() - 72, 20),
                               Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                               r["desc"])
                self._paint_switch(p, r["switch"], bool(self._values[r["key"]]))
                continue

            if kind == "path":
                path = str(self._mirror_path or "").strip()
                p.setFont(font_num(13))
                p.setPen(C_TEXT_DIM if path else C_TEXT_OFF)
                fm = QFontMetrics(p.font())
                text = path if path else "（未设置目录）"
                avail = r["btn"].left() - rect.left() - 16
                p.drawText(QRect(rect.left(), rect.top(), avail, rect.height()),
                           Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine,
                           fm.elidedText(text, Qt.TextElideMode.ElideMiddle, avail))
                paint_btn(p, r["btn"], "选目录",
                          state=self._btn.state("mirror_pick"),
                          font=font_ui(15, 700), radius=2)
                continue

            if kind == "mini":
                act = r.get("action") or ""
                locked = ((act == "qiaoshou_link" and self._link_busy)
                          or (act == "agent_setup" and self._agent_busy))
                label = "检测中…" if locked else r["title"]
                paint_btn(p, r["btn"], label, state=self._btn.state(act),
                          font=font_ui(15, 700), radius=2)
                if r.get("btn2") is not None:
                    paint_btn(p, r["btn2"], "打开目录",
                              state=self._btn.state("mirror_open"),
                              font=font_ui(14, 700), radius=2)
                if r.get("undo") is not None:
                    paint_btn(p, r["undo"], "解除",
                              state=self._btn.state("qiaoshou_unlink"),
                              font=font_ui(14, 700), text_color=C_WARN, radius=2)
                text_l = r["btn"].right() + 12
                text_r = (r["undo"].left() if r.get("undo") is not None
                          else r["rect"].right()) - 12
                if r.get("btn2") is not None:
                    text_r = min(text_r, r["btn2"].left() - 12)
                box = QRect(text_l, r["rect"].top(), max(0, text_r - text_l), H_MINI)
                state_text = (self._agent_state if act == "agent_setup"
                              else self._link_state)
                if state_text and box.width() > 20:
                    p.setFont(font_ui(14, 400))
                    p.setPen(C_TEXT_DIM)
                    p.drawText(box,
                               Qt.AlignmentFlag.AlignVCenter
                               | Qt.AlignmentFlag.AlignLeft,
                               p.fontMetrics().elidedText(
                                   state_text, Qt.TextElideMode.ElideRight,
                                   box.width()))
                continue

            if kind == "entry":
                self._paint_entry(p, r)
                continue
        p.restore()

        # 视口底与支持作者条之间：1px 双线（上 #33383F，下 #070909），线到橙条留 16px
        line_y = VIEW.bottom() + 8
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(CONTENT_L, line_y, CONTENT_R, line_y)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawLine(CONTENT_L, line_y + 1, CONTENT_R, line_y + 1)

        # 视口上下收口：还有内容时压一层渐隐，暗示能继续滚
        if self._max_scroll > 0 and self._scroll > 0:
            g = QLinearGradient(0, VIEW.top(), 0, VIEW.top() + 22)
            g.setColorAt(0.0, QColor(26, 29, 34, 235))
            g.setColorAt(1.0, QColor(26, 29, 34, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawRect(QRect(VIEW.left(), VIEW.top(), VIEW.width(), 22))
        if self._max_scroll > 0 and self._scroll < self._max_scroll:
            g = QLinearGradient(0, VIEW.bottom() - 26, 0, VIEW.bottom())
            g.setColorAt(0.0, QColor(26, 29, 34, 0))
            g.setColorAt(1.0, QColor(26, 29, 34, 235))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawRect(QRect(VIEW.left(), VIEW.bottom() - 26, VIEW.width(), 26))

        # 滚动条
        thumb = self._thumb_rect()
        if thumb is not None:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 14))
            p.drawRoundedRect(QRect(thumb.left(), VIEW.top(), 4, VIEW.height()), 2, 2)
            p.setBrush(QColor(176, 183, 191, 120))
            p.drawRoundedRect(thumb, 2, 2)

        # 支持作者（独立暖色条，固定）
        self._paint_support_bar(p)

        # 页脚
        paint_btn(p, self.CANCEL_BTN, "取消", state=self._btn.state("cancel"),
                  font=font_px(17, 700), radius=3)
        paint_btn(p, self.OK_BTN, "保存", accent=True,
                  state=self._btn.state("ok"),
                  font=font_px(17, 800), radius=3)

        p.end()

        # 首帧真的画完了：量"打开到可见"的埋点在这里收尾（0.7.19 卡顿整改）
        cb = getattr(self, "_on_first_paint", None)
        if cb is not None:
            self._on_first_paint = None
            try:
                cb()
            except Exception:          # noqa: BLE001
                pass


# -------------------------------------------------------------------------- 快捷解锁面板
QUICK_CHANNELS = ("hello", "nfc", "phone", "voice")
QUICK_TITLES = {"hello": "Windows Hello 人脸/指纹",
                "nfc": "NFC 卡（PC/SC）",
                "phone": "手机验证器（TOTP）",
                "voice": "语音二次确认"}
QUICK_PANEL = QRect(48, 88, 664, 1184)
QUICK_ROW_TOP = 168
QUICK_ROW_GAP = 96


class QuickUnlockPanel(QWidget):
    """快捷解锁四通道：状态行 + 开启 / 吊销 + 一行说明。

    只解开本机包裹的库密钥；主密码永远是后备，信封格式不动。
    """

    quick_enable = Signal(str)
    quick_disable = Signal(str)
    cancelled = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._hover = None
        self._states: dict[str, dict] = {ch: {} for ch in QUICK_CHANNELS}
        self._rows: dict[str, dict] = {}
        for i, ch in enumerate(QUICK_CHANNELS):
            top = QUICK_ROW_TOP + i * QUICK_ROW_GAP
            right = QUICK_PANEL.right() - PAD
            self._rows[ch] = {
                "top": top,
                "btn": QRect(right - 176, top + 14, 176, 46),
            }
        self.CLOSE_BTN = QRect(QUICK_PANEL.left() + PAD, QUICK_PANEL.bottom() - 96,
                               190, 56)
        self._btn = BtnLayer()

    def load_quick(self, states: dict) -> None:
        for ch in QUICK_CHANNELS:
            self._states[ch] = dict((states or {}).get(ch) or {})
        self.update()

    def _register_buttons(self) -> None:
        self._btn.clear()
        self._btn.add("close", self.CLOSE_BTN)
        for ch in QUICK_CHANNELS:
            st = self._states[ch]
            # 还没探测过（available=None）允许点，开启时才当场探测；只有明确不可用才禁用
            self._btn.add(f"ch:{ch}", self._rows[ch]["btn"],
                          enabled=st.get("available") is not False)

    def _hits(self, p) -> str | None:
        if self.CLOSE_BTN.contains(p):
            return "close"
        for ch in QUICK_CHANNELS:
            st = self._states[ch]
            if st.get("enabled") and self._rows[ch]["btn"].contains(p):
                return f"disable:{ch}"
            if st.get("available") and not st.get("enabled") \
                    and self._rows[ch]["btn"].contains(p):
                return f"enable:{ch}"
            if st.get("available") is None and not st.get("enabled") \
                    and self._rows[ch]["btn"].contains(p):
                return f"enable:{ch}"      # 还没探测过：允许点，开启时才当场探测
        return None

    def mousePressEvent(self, e) -> None:
        p = e.position().toPoint()
        self._register_buttons()
        key = self._btn.press(p)
        if key == "close":
            self.cancelled.emit()
            return
        if key and key.startswith("ch:"):
            ch = key.split(":", 1)[1]
            if self._states[ch].get("enabled"):
                self.quick_disable.emit(ch)
            else:
                self.quick_enable.emit(ch)
            return

    def mouseMoveEvent(self, e) -> None:
        p = e.position().toPoint()
        self._register_buttons()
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

    def _status_text(self, ch: str, st: dict) -> tuple[str, object]:
        if st.get("enabled"):
            bound = str(st.get("boundAt") or "")
            tail = f" · 绑定 {bound}" if bound else ""
            if st.get("locked"):
                return f"已锁定 · 失败次数过多{tail}", C_WARN
            return f"已开启{tail}", C_GLOW
        if st.get("available") is False:
            return f"不可用：{st.get('reason') or '未知原因'}", C_TEXT_OFF
        return "未开启 · 点开启时当场检测", C_TEXT_DIM

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._register_buttons()

        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)
        paint_panel(p, QUICK_PANEL, radius=3, base_hex="#1A1D22")

        p.setFont(font_ui(22, 800))
        p.setPen(C_TEXT)
        p.drawText(QUICK_PANEL.left() + PAD, QUICK_PANEL.top() + 50, "快捷解锁")
        p.setFont(font_ui(13))
        p.setPen(C_TEXT_OFF)
        p.drawText(QUICK_PANEL.left() + PAD, QUICK_PANEL.top() + 74,
                   "只解开本机包裹，主密码永远可用")

        for ch in QUICK_CHANNELS:
            st = self._states[ch]
            row = self._rows[ch]
            top = row["top"]
            p.setFont(font_ui(17, 700))
            p.setPen(C_TEXT)
            p.drawText(QUICK_PANEL.left() + PAD, top + 32, QUICK_TITLES[ch])
            status, col = self._status_text(ch, st)
            p.setFont(font_ui(12))
            p.setPen(col)
            p.drawText(QUICK_PANEL.left() + PAD, top + 54, status)

            btn = row["btn"]
            if st.get("enabled"):
                label, danger, accent = "吊销", True, False
            elif st.get("available") is not False:
                label, danger, accent = "开启", False, True
            else:
                label, danger, accent = "不可用", False, False
            paint_btn(p, btn, label, state=self._btn.state(f"ch:{ch}"),
                      danger=danger, accent=accent,
                      font=font_ui(16, 700), radius=2)

        paint_btn(p, self.CLOSE_BTN, "关闭", state=self._btn.state("close"),
                  font=font_ui(17, 700), radius=3)

        p.end()

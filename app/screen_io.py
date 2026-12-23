"""存放与备份面板（S4）：导出加密备份 / 从别人的库导入并合并。

只做两件事，其余一概不做：

1. **导出** = 把当前 `vault.pvault` 这份**加密信封原件**原样复制一份出去。
   不重新加密、不转明文、不改格式——拿到文件的人没有主密码照样打不开。
   所以"导出"这个词在这里就是 `shutil.copy2`，一个字节都不重写。

2. **导入并合并** = 用 `Vault` 打开**另一个库**（可能属于别人、可能是别的主密码），
   校验通过后只把 entries 合并进来：同 id 取 `updatedAt` 新的那份、目标与标题都一样的跳过、
   别的照加。**不删本地任何一条，不动本地 settings / trash / 主密码。**

对外（Main 只接这几个）：
    panel = IOPanel(vault)             # vault 可以是 None（库没打开时只显示提示）
    panel.closed.connect(fn)           # 用户要关掉这层面板
    panel.exported.connect(fn)         # fn(绝对路径)  导出成功
    panel.imported.connect(fn)         # fn(stats)     合并成功，Main 据此刷新列表
    panel.open_menu()                  # 打开时先复位到主页
    panel.set_vault(vault)             # 库换了/锁了再挂一次

纯逻辑（不碰 Qt，测试直接调）：
    merge_entries(existing, incoming) -> {"added","updated","skipped","total"}
    export_copy(vault, dest) -> dest
    read_envelope_info(path) -> {"path","name","size","savedAt","env"}
    import_merge(vault, src, password) -> {"ok","added","updated","skipped","total",...}

红线：
    - pwm-v2 信封格式一个字节不改，导入导出都走 `pwm.format` / `pwm.vault`，不自己拼 JSON。
    - 导入时对方的明文只在 `import_merge` 里活一小会儿：读完就 `lock()`，且只搬 dict 的深拷贝。
    - 明文不落盘、不进日志：本文件任何地方都不打印密码。
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import sys
from datetime import datetime

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygon
from PySide6.QtWidgets import QFileDialog, QLineEdit, QWidget

from ui_theme import (
    C_GLOW,
    C_GLOW_RED,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    font_num,
    font_ui,
    paint_btn,
    paint_glow_line,
    paint_inset,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

# 后端就在仓库隔壁：不装包，直接 import（和 main.py / demo_lib.py 同一套办法）
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
_PWM_ROOT = os.path.join(os.path.dirname(_APP_DIR), "PwmVault")
if os.path.isdir(_PWM_ROOT) and _PWM_ROOT not in sys.path:
    sys.path.insert(0, _PWM_ROOT)

from pwm import format as fmt  # noqa: E402
from pwm.format import BadEnvelope, BadPassword  # noqa: E402
from pwm.vault import Vault  # noqa: E402

W, H = 760, 1340

PANEL = QRect(48, 330, 664, 620)
PAD = 28

# 菜单态：三行只读读数 + 两个动作键 + 一个关闭键
INFO_TOP = 104
INFO_GAP = 68
INFO_H = 56
EXPORT_BTN_REL = 322
IMPORT_BTN_REL = 408
NOTE_REL = 498

# 导入态：两个只读读数 + 主密码槽 + 一句结果
PWD_LABEL_REL = 246
PWD_SLOT_REL = 258
MSG_REL = 336

# 完成态：一块大读数
SUM_REL = 104
SUM_H = 180
SUM_NOW_REL = 310
SUM_FROM_REL = 378

# 导入态：合并规则说明（把空白处说成人话）
RULES_REL = 366

BTN_H = 46
BTN_BOTTOM_OFF = 16          # 底排按钮距面板下沿


class TransferError(Exception):
    """导出/导入做不下去时抛这个，文案直接给人看。"""


# 离屏平台（QT_QPA_PLATFORM=offscreen）没有系统字库，families() 是空的，
# 中文会全渲染成豆腐块。自测截图前把系统字体按文件注册进去，截图才看得出字。
_SYSTEM_FONTS = (
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\consola.ttf",
    r"C:\Windows\Fonts\consolab.ttf",
    r"C:\Windows\Fonts\simhei.ttf",
)


def load_system_fonts() -> int:
    """给离线/离屏渲染注册系统字体，返回注册到的字体族个数。"""
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication

    if QApplication.instance() is None:
        return 0
    total = 0
    for path in _SYSTEM_FONTS:
        if not os.path.exists(path):
            continue
        idx = QFontDatabase.addApplicationFont(path)
        if idx >= 0:
            total += len(QFontDatabase.applicationFontFamilies(idx))
    return total


# --------------------------------------------------------------------------
# 纯逻辑：信封检查 / 导出 / 合并
# --------------------------------------------------------------------------
def _norm_host(value: object) -> str:
    """和网页版 normHost 同口径：小写、去协议、去路径、去端口、去尾点。

    比网页版多剥一层前导 `www.`：判重时 `www.github.com` 和 `github.com`
    是同一个站点，否则同一条身份会被两份库各存一份。
    """
    s = str(value or "").strip().lower()
    if "://" in s:
        s = s.split("://", 1)[1]
    s = s.split("/")[0].split("?")[0].split("#")[0]
    s = s.split("@")[-1]
    if ":" in s:
        head, _, tail = s.rpartition(":")
        if tail.isdigit():
            s = head
    if s.endswith("."):
        s = s[:-1]
    if s.startswith("www.") and len(s) > 4:
        s = s[4:]
    return s


def _targets_key(entry: dict) -> str:
    parts = []
    for t in entry.get("targets") or []:
        if not isinstance(t, dict):
            continue
        kind = str(t.get("type") or "")
        value = _norm_host(t.get("value"))
        if kind and value:
            parts.append(f"{kind}:{value}")
    return "|".join(sorted(parts))


def _ts(value: object) -> float:
    """ISO 时间串 → 时间戳；解不出来当 0（老到什么年代都算不过别人的新）。"""
    if not value:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return 0.0
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if dt.tzinfo is None:
        # 应用写出的时间都带偏移；真碰上裸时间，按本机时区算（与网页版 Date 解析一致）
        dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return dt.timestamp()


def merge_entries(existing: list[dict], incoming: list[dict]) -> dict:
    """把 incoming 合并进 existing（原地改 existing），口径与网页版 mergeEntries 一致。

    - 同 id：`updatedAt` 更新的那份整条盖过去，否则跳过；
    - 不同 id 但标题 + 目标清单一致：当作重复，跳过；
    - 对方的删除记录（`deletedAt`）一律不搬：导入只做加法，不能让别人的删除删掉自己的条目。
    """
    stats = {"added": 0, "updated": 0, "skipped": 0, "total": 0}
    by_id = {e.get("id"): e for e in existing if isinstance(e, dict)}

    for inc in incoming or []:
        if not isinstance(inc, dict):
            stats["skipped"] += 1
            stats["total"] += 1
            continue
        stats["total"] += 1

        if inc.get("deletedAt"):
            stats["skipped"] += 1
            continue
        if not inc.get("id"):
            stats["skipped"] += 1
            continue

        same = by_id.get(inc["id"])
        if same is not None:
            if _ts(inc.get("updatedAt")) > _ts(same.get("updatedAt")):
                same.clear()
                same.update(copy.deepcopy(inc))
                stats["updated"] += 1
            else:
                stats["skipped"] += 1
            continue

        key = ((inc.get("title") or "").strip(), _targets_key(inc))
        dup = None
        for cand in existing:
            if not isinstance(cand, dict) or cand.get("deletedAt"):
                continue
            if ((cand.get("title") or "").strip(), _targets_key(cand)) == key:
                dup = cand
                break
        if dup is not None:
            stats["skipped"] += 1
            continue

        fresh = copy.deepcopy(inc)
        existing.append(fresh)
        by_id[fresh["id"]] = fresh
        stats["added"] += 1

    return stats


def read_envelope_info(path: str) -> dict:
    """只读信封外壳：确认"这是个密码保险柜备份"，并给出能给人看的信息。不解密。"""
    full = os.path.abspath(path)
    if not os.path.exists(full):
        raise TransferError("找不到这个文件")
    try:
        env = fmt.read_file(full)
    except (OSError, ValueError):
        raise TransferError("这个文件不像密码保险柜备份（读不出信封）")
    if not isinstance(env, dict) or env.get("app") != fmt.APP:
        raise TransferError("这不是密码保险柜备份")
    if not env.get("ct"):
        raise TransferError("信封里没有密文，文件可能没写完")
    try:
        version = int(env.get("v") or 0)
    except (TypeError, ValueError):
        raise TransferError("信封版本读不出来")
    if version != fmt.VERSION:
        raise TransferError(f"库版本 {version} 不支持（只认 pwm-v2）")
    kdf = env.get("kdf") or {}
    if not isinstance(kdf, dict) or kdf.get("name") != "argon2id" or not kdf.get("salt"):
        raise TransferError("信封的 KDF 参数不对")
    # 参数不全会让下游抛裸 KeyError，这里一次挡掉（缺一个字节都打不开，不如早说）
    for key in ("m", "t", "p"):
        try:
            int(kdf[key])
        except (KeyError, TypeError, ValueError):
            raise TransferError("信封的 KDF 参数不全，这个备份可能被截断了")
    if not env.get("iv"):
        raise TransferError("信封里没有 IV，这个备份可能被截断了")
    try:
        size = os.path.getsize(full)
    except OSError:
        size = 0
    return {"path": full, "name": os.path.basename(full), "size": size,
            "savedAt": str(env.get("savedAt") or ""), "env": env}


def export_copy(vault, dest: str, *, save_first: bool = True) -> str:
    """导出 = 复制加密信封原件。先落盘一次，保证导出的就是最新的那份。"""
    if vault is None or not getattr(vault, "path", ""):
        raise TransferError("库没打开，没东西可导出")
    src = os.path.abspath(vault.path)
    if not os.path.exists(src):
        raise TransferError("库文件还不存在，先在界面上做一次保存")

    # 导出前把内存里的改动写进磁盘，否则导出的是上一版
    if save_first and getattr(vault, "unlocked", False):
        try:
            vault.save()
        except Exception as exc:                       # 保存失败就别导出了
            raise TransferError(f"导出前保存失败：{exc}")

    full = os.path.abspath(dest)
    if os.path.exists(full):
        try:
            if os.path.samefile(src, full):
                raise TransferError("目标就是正在用的库文件，换一个名字")
        except OSError:
            pass
    folder = os.path.dirname(full)
    if folder:
        os.makedirs(folder, exist_ok=True)

    # 先在库里留痕再复制：复制出来的那份就是"这一刻的库"，
    # 于是导出文件的字节 = 库文件的字节（审计条目也跟着走，谁导出过有据可查）。
    if getattr(vault, "unlocked", False):
        try:
            vault.audit("export", os.path.basename(full), "ok")
        except Exception:
            pass
    try:
        shutil.copy2(src, full)
    except OSError as exc:
        raise TransferError(f"写不进去：{exc}")
    return full


def import_merge(vault, src: str, password: str) -> dict:
    """打开另一个库（不同主密码也行），把它的 entries 合并进当前库。

    当前库必须已解锁——合并完要直接落盘，锁着就没法写。
    """
    if vault is None:
        raise TransferError("库没打开，先解锁")
    if not getattr(vault, "unlocked", False):
        raise TransferError("库是锁着的，先解锁再导入")
    if not password:
        raise TransferError("请输入这个备份的主密码")

    info = read_envelope_info(src)
    try:
        if os.path.exists(vault.path) and os.path.samefile(info["path"], vault.path):
            raise TransferError("这就是当前这个库，不用导入")
    except OSError:
        pass

    other = Vault(info["path"])
    try:
        other.load()
        other.unlock(password)
        # entries 里带 deletedAt 的也一起读出来：那些删除标记要在 merge 里被识别并丢掉
        # （回收站另存 data["trash"]，不参与导入——导入只做加法）
        incoming = list(other.entries(include_deleted=True))
    except BadPassword:
        raise TransferError("主密码不对，或这个备份已经损坏")
    except BadEnvelope as exc:
        raise TransferError(str(exc) or "信封不对")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise TransferError(f"读不出这个备份：{exc}")
    finally:
        other.lock()                                   # 对方的明文到此为止

    data = getattr(vault, "data", None)
    if data is None:
        raise TransferError("库是锁着的，先解锁再导入")
    entries = data.setdefault("entries", [])
    stats = merge_entries(entries, incoming)

    changed = stats["added"] + stats["updated"]
    if changed:
        vault.save()
        try:
            vault.audit("import", info["name"], "ok",
                        detail=f"+{stats['added']} ~{stats['updated']} ={stats['skipped']}")
        except Exception:
            pass

    stats.update({"ok": True, "name": info["name"], "path": info["path"],
                  "savedAt": info["savedAt"]})
    return stats


# --------------------------------------------------------------------------
# 界面
# --------------------------------------------------------------------------
def _caps_font(size: int = 10, spacing: int = 2, weight: int = 400) -> QFont:
    """小铭文（Consolas 拉开字距），和列表屏的 _caps 同一个味道。"""
    f = font_num(size, weight)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def _shift(color: QColor, delta: int) -> QColor:
    return QColor(max(0, min(255, color.red() + delta)),
                  max(0, min(255, color.green() + delta)),
                  max(0, min(255, color.blue() + delta)))


def _ago(stamp: float) -> str:
    import time as _t

    age = max(0.0, _t.time() - stamp)
    if age < 90:
        return "刚刚"
    if age < 3600:
        return f"{int(age // 60)} 分钟前"
    if age < 86400:
        return f"{int(age // 3600)} 小时前"
    return f"{int(age // 86400)} 天前"


class _PwdEdit(QLineEdit):
    """透明输入框：底色与边框全交给自绘凹槽，它只管文字和光标。"""

    def __init__(self, parent: QWidget, placeholder: str):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setEchoMode(QLineEdit.EchoMode.Password)
        self.setStyleSheet(
            "QLineEdit{background:transparent;border:none;color:#E6E8EB;"
            "selection-background-color:#2E7D5B;selection-color:#F2FFF8;"
            "padding:0 12px;}"
        )
        self.setFont(font_ui(18, 600))


class IOPanel(QWidget):
    """盖在列表屏上的一层面板：主页 / 导入 / 完成 三个态，全自绘。"""

    closed = Signal()
    exported = Signal(str)
    imported = Signal(dict)

    def __init__(self, vault=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        self._vault = vault
        self._state = "menu"           # menu / import / done
        self._stage: dict | None = None
        self._stats: dict | None = None
        self._msg = ""
        self._msg_bad = False
        self._hover: str | None = None
        self._press: str | None = None
        self._btn = BtnLayer()

        # 菜单态
        self.EXPORT_BTN = QRect(PANEL.left() + PAD, PANEL.top() + EXPORT_BTN_REL,
                                PANEL.width() - PAD * 2, 72)
        self.IMPORT_BTN = QRect(PANEL.left() + PAD, PANEL.top() + IMPORT_BTN_REL,
                                PANEL.width() - PAD * 2, 72)
        # 页脚：按钮高 46、距面板底 16，右对齐组；单键右对齐，双键等宽
        self.CLOSE_BTN = QRect(PANEL.right() - PAD - 190,
                              PANEL.bottom() - BTN_BOTTOM_OFF - BTN_H,
                              190, BTN_H)

        # 导入态
        self.PWD_SLOT = QRect(PANEL.left() + PAD, PANEL.top() + PWD_SLOT_REL,
                              PANEL.width() - PAD * 2, 52)
        _foot_w = (PANEL.width() - PAD * 2 - 16) // 2
        self.CANCEL_BTN = QRect(PANEL.left() + PAD,
                                PANEL.bottom() - BTN_BOTTOM_OFF - BTN_H, _foot_w, BTN_H)
        self.OK_BTN = QRect(PANEL.right() - PAD - _foot_w,
                            PANEL.bottom() - BTN_BOTTOM_OFF - BTN_H, _foot_w, BTN_H)

        # 完成态
        self.DONE_BTN = QRect(PANEL.left() + PAD,
                              PANEL.bottom() - BTN_BOTTOM_OFF - BTN_H,
                              PANEL.width() - PAD * 2, BTN_H)

        self._btn.add("export", self.EXPORT_BTN)
        self._btn.add("import", self.IMPORT_BTN)
        self._btn.add("close", self.CLOSE_BTN)
        self._btn.add("cancel", self.CANCEL_BTN)
        self._btn.add("ok", self.OK_BTN)
        self._btn.add("done", self.DONE_BTN)

        self._pwd = _PwdEdit(self, "这个备份的主密码")
        self._pwd.setGeometry(self.PWD_SLOT.adjusted(1, 1, -1, -1))
        self._pwd.returnPressed.connect(self._confirm_import)
        self._pwd.hide()

    # ---------------------------------------------------------------- 数据
    def set_vault(self, vault) -> None:
        self._vault = vault
        self.update()

    @property
    def vault(self):
        return self._vault

    def open_menu(self) -> None:
        """复位到主页（每次打开面板先调这个）。"""
        self._state = "menu"
        self._stage = None
        self._stats = None
        self._msg = ""
        self._msg_bad = False
        self._press = None
        self._pwd.clear()
        self._pwd.hide()
        self.setFocus()
        self.update()

    def _entries(self) -> list[dict]:
        if self._vault is None:
            return []
        try:
            return list(self._vault.entries())
        except Exception:
            return []

    def _counts(self) -> tuple[int, int]:
        """(活着的条数, 回收站条数)。锁着也能读，读不到就当 0。"""
        live = len(self._entries())
        trash = 0
        try:
            trash = len(self._vault.trash_items())
        except Exception:
            trash = 0
        return live, trash

    def _backup_line(self) -> str:
        """最近一次滚动备份距现在多久、一共留了几份。"""
        try:
            import glob

            folder = self._vault.backup_dir
            files = sorted(glob.glob(os.path.join(folder, "vault-*.pvault")))
            if not files:
                return "还没有滚动备份 · 每次保存自动留一份"
            newest = max(files, key=lambda p: os.path.getmtime(p))
            return f"{_ago(os.path.getmtime(newest))} · 共 {len(files)} 份"
        except Exception:
            return "—"

    def _suggest_path(self) -> str:
        """默认导出名：和网页版一样带日期。"""
        import time as _t

        stamp = _t.strftime("%Y%m%d")
        folder = ""
        try:
            folder = os.path.dirname(os.path.abspath(self._vault.path))
        except Exception:
            folder = ""
        name = f"密码保险柜备份_{stamp}.pvault"
        return os.path.join(folder, name) if folder else name

    # ---------------------------------------------------------------- 动作
    def export_to(self, dest: str) -> str | None:
        """把加密信封复制到 dest。成功返回绝对路径，失败在面板上说话。"""
        try:
            path = export_copy(self._vault, dest)
        except TransferError as exc:
            self._say(str(exc), bad=True)
            return None
        except Exception as exc:                        # 兜底：不许把异常糊在脸上
            self._say(f"导出失败：{exc}", bad=True)
            return None
        self._say(f"已导出 {os.path.basename(path)}", bad=False)
        self.exported.emit(path)
        return path

    def stage_csv(self, src: str) -> dict:
        """选中的是浏览器导出的 CSV：明文，不用主密码，直接并进来。

        口径：同一站点(host)+同一账号已经在库里就跳过（不覆盖你现在的密码），
        其余新增。字段名照 pwm-v2，一个不改。
        """
        import importer

        try:
            st = importer.merge_into(self._vault, src)
        except ValueError as exc:
            self._say(str(exc), bad=True)
            return {"ok": False, "error": str(exc)}
        except OSError as exc:
            self._say(f"读不出这个文件：{exc}", bad=True)
            return {"ok": False, "error": str(exc)}
        stats = {
            "kind": "csv",
            "name": os.path.basename(src) if src else "CSV",
            "savedAt": "浏览器导出的 CSV",
            "added": st["added"], "updated": 0, "skipped": st["skipped"],
            "bad": st["bad"], "rows": st["rows"],
        }
        self._stats = stats
        self._msg = ""
        self._msg_bad = False
        self._set_state("done")
        self.imported.emit(dict(stats))
        return {"ok": True, **stats}

    def stage_import(self, src: str) -> dict:
        """选完文件先只验外壳，不碰密码；密码留给下一步。"""
        try:
            info = read_envelope_info(src)
            if os.path.exists(getattr(self._vault, "path", "") or ""):
                if os.path.samefile(info["path"], self._vault.path):
                    raise TransferError("这就是当前这个库，不用导入")
        except TransferError as exc:
            self._say(str(exc), bad=True)
            return {"ok": False, "error": str(exc)}
        except OSError as exc:
            self._say(f"读不出这个文件：{exc}", bad=True)
            return {"ok": False, "error": str(exc)}

        self._stage = info
        self._msg = ""
        self._msg_bad = False
        self._set_state("import")
        self._pwd.clear()
        self._pwd.setFocus()
        return {"ok": True, **{k: info[k] for k in ("path", "name", "size", "savedAt")}}

    def confirm_import(self, password: str | None = None) -> dict:
        """校验对方主密码 → 合并 → 落盘。返回 stats（失败带 error）。"""
        return self._run_import(self._pwd.text() if password is None else password)

    def _confirm_import(self) -> None:
        self._run_import(self._pwd.text())

    def _run_import(self, password: str) -> dict:
        if self._stage is None:
            return {"ok": False, "error": "还没有选备份文件"}
        if not password:
            self._say("请输入这个备份的主密码", bad=True)
            self._pwd.setFocus()
            return {"ok": False, "error": "empty password"}

        # Argon2id 要跑几百毫秒到一秒，先把"正在校验"画出来
        self._say("正在校验主密码…", bad=False)
        from PySide6.QtWidgets import QApplication

        QApplication.processEvents()

        try:
            stats = import_merge(self._vault, self._stage["path"], password)
        except TransferError as exc:
            self._say(str(exc), bad=True)
            self._pwd.selectAll()
            self._pwd.setFocus()
            return {"ok": False, "error": str(exc), "stats": None}
        except Exception as exc:
            self._say(f"合并失败：{exc}", bad=True)
            return {"ok": False, "error": str(exc), "stats": None}

        self._stats = stats
        self._msg = ""
        self._msg_bad = False
        self._pwd.clear()
        self._set_state("done")
        self.imported.emit(dict(stats))
        return stats

    def _say(self, text: str, *, bad: bool) -> None:
        self._msg = text
        self._msg_bad = bool(bad)
        self.update()

    def _set_state(self, state: str) -> None:
        self._state = state
        self._pwd.setVisible(state == "import")
        if state != "import":
            self._pwd.clear()
        self.update()

    # ---------------------------------------------------------------- 命中
    def _hit(self, pos: QPoint) -> str | None:
        if self._state == "menu":
            if self.EXPORT_BTN.contains(pos):
                return "export"
            if self.IMPORT_BTN.contains(pos):
                return "import"
            if self.CLOSE_BTN.contains(pos):
                return "close"
        elif self._state == "import":
            if self.PWD_SLOT.contains(pos):
                return "pwd"
            if self.CANCEL_BTN.contains(pos):
                return "cancel"
            if self.OK_BTN.contains(pos):
                return "ok"
        elif self._state == "done":
            if self.DONE_BTN.contains(pos):
                return "done"
        return "panel" if PANEL.contains(pos) else "outside"

    def _activate(self, hit: str) -> None:
        if hit == "export":
            path, _ = QFileDialog.getSaveFileName(
                self, "导出加密备份", self._suggest_path(), "密码保险柜备份 (*.pvault)")
            if path:
                if not path.lower().endswith(".pvault"):
                    path += ".pvault"
                self.export_to(path)
        elif hit == "import":
            start = ""
            try:
                start = os.path.dirname(os.path.abspath(self._vault.path))
            except Exception:
                start = ""
            path, _ = QFileDialog.getOpenFileName(
                self, "选备份文件，或浏览器导出的 CSV", start,
                "密码保险柜备份 (*.pvault);;浏览器导出的 CSV (*.csv);;所有文件 (*.*)")
            if path:
                import importer

                if importer.looks_like_csv(path):
                    # CSV 是明文的，不用问主密码，直接并；跳过的不覆盖已有条目
                    self.stage_csv(path)
                else:
                    self.stage_import(path)
        elif hit == "close":
            self.closed.emit()
        elif hit == "cancel":
            self.open_menu()
        elif hit == "ok":
            self._confirm_import()
        elif hit == "done":
            self.closed.emit()
        elif hit == "outside" and self._state == "menu":
            self.closed.emit()

    # ---------------------------------------------------------------- 事件
    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        key = self._btn.press(e.position().toPoint())
        if key is None:
            return
        self._press = key
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        hit = self._hit(e.position().toPoint())
        was = self._press
        self._press = None
        self.update()
        if was and hit == was:
            self._activate(was)

    def mouseMoveEvent(self, e) -> None:
        hit = self._hit(e.position().toPoint())
        if hit != self._hover:
            self._hover = hit
            clickable = hit not in (None, "panel", "pwd", "outside")
            self.setCursor(Qt.CursorShape.PointingHandCursor if clickable
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, e) -> None:
        self._hover = None
        self.update()

    def keyPressEvent(self, e) -> None:
        key = e.key()
        if key == Qt.Key.Key_Escape:
            if self._state == "menu":
                self.closed.emit()
            else:
                self.open_menu()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._state == "done":
            self.closed.emit()

    # ---------------------------------------------------------------- 绘制
    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)
        paint_panel(p, PANEL, radius=3, base_hex="#1A1D22")

        if self._state == "menu":
            self._paint_menu(p)
        elif self._state == "import":
            self._paint_import(p)
        else:
            self._paint_done(p)

        p.end()

    # ---- 通用零件 ----
    def _title(self, p: QPainter, text: str, sub: str) -> None:
        p.setFont(font_ui(23, 700))
        p.setPen(C_TEXT)
        p.drawText(QRect(PANEL.left() + PAD, PANEL.top() + 34,
                         PANEL.width() - PAD * 2, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
        p.setFont(font_ui(15, 400))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(PANEL.left() + PAD, PANEL.top() + 66,
                         PANEL.width() - PAD * 2, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, sub)
        # 页头下双线：上 #33383F 1px，下 #070909 1px
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(PANEL.left() + PAD, PANEL.top() + 96,
                   PANEL.right() - PAD, PANEL.top() + 96)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawLine(PANEL.left() + PAD, PANEL.top() + 97,
                   PANEL.right() - PAD, PANEL.top() + 97)

    def _readout(self, p: QPainter, slot: QRect, label: str, value: str,
                 color: QColor = C_TEXT) -> None:
        """一行只读读数：挖进去的槽 + 小铭文 + 等宽读数。"""
        paint_inset(p, slot, depth=3, radius=3)
        p.setFont(_caps_font(10, 1))
        p.setPen(C_TEXT_OFF)
        p.drawText(slot.left() + 14, slot.top() + 19, label)
        f = font_num(13)
        p.setFont(f)
        p.setPen(color)
        fm = QFontMetrics(f)
        text = fm.elidedText(value, Qt.TextElideMode.ElideMiddle, slot.width() - 28)
        p.drawText(QRect(slot.left() + 14, slot.top() + 24, slot.width() - 28, 24),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)

    def _key(self, p: QPainter, rect: QRect, key: str, label: str, *,
             icon: str | None = None, primary: bool = False,
             quiet: bool = False, enabled: bool = True) -> None:
        accent = primary
        text_col = C_GLOW if primary else (C_TEXT_DIM if quiet else C_TEXT)
        if not enabled:
            text_col = C_TEXT_OFF
        icon_draw = None
        if icon:
            def icon_draw(qp: QPainter, ir: QRect, col: QColor) -> None:
                self._icon(qp, icon, ir, col, QColor("#22262C"))
        paint_btn(p, rect, label, accent=accent, icon_draw=icon_draw,
                  text_color=text_col, font=font_ui(17, 800 if primary else 700),
                  state=self._btn.state(key, enabled=enabled))

    def _icon(self, p: QPainter, kind: str, r: QRect, col: QColor,
              bg: QColor) -> None:
        """几何小图标：出库=托盘+上箭头，入库=托盘+下箭头。没有一个 emoji。"""
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(col, 1.8)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy = r.center().x(), r.center().y()

        if kind == "out":
            p.drawPolyline(QPolygon([QPoint(r.left() + 2, cy + 3),
                                     QPoint(r.left() + 2, r.bottom() - 2),
                                     QPoint(r.right() - 2, r.bottom() - 2),
                                     QPoint(r.right() - 2, cy + 3)]))
            p.drawLine(cx, r.bottom() - 8, cx, r.top() + 1)
            p.drawPolyline(QPolygon([QPoint(cx - 4, r.top() + 5),
                                     QPoint(cx, r.top() + 1),
                                     QPoint(cx + 4, r.top() + 5)]))
        else:
            p.drawPolyline(QPolygon([QPoint(r.left() + 2, cy - 3),
                                     QPoint(r.left() + 2, r.bottom() - 2),
                                     QPoint(r.right() - 2, r.bottom() - 2),
                                     QPoint(r.right() - 2, cy - 3)]))
            p.drawLine(cx, r.top() + 1, cx, r.bottom() - 8)
            p.drawPolyline(QPolygon([QPoint(cx - 4, r.bottom() - 12),
                                     QPoint(cx, r.bottom() - 8),
                                     QPoint(cx + 4, r.bottom() - 12)]))
        p.restore()

    def _note(self, p: QPainter, text: str, bad: bool = False) -> None:
        p.setFont(font_ui(12))
        p.setPen(C_GLOW_RED if bad else C_TEXT_OFF)
        p.drawText(QRect(PANEL.left() + PAD, PANEL.top() + NOTE_REL - 6,
                         PANEL.width() - PAD * 2, 20),
                   Qt.AlignmentFlag.AlignHCenter, text)

    # ---- 主页 ----
    def _paint_menu(self, p: QPainter) -> None:
        self._title(p, "存放与备份",
                    "导出的是加密信封原件；导入只做加法，不删你已有的条目")

        live, trash = self._counts()
        try:
            vault_path = os.path.abspath(self._vault.path) if self._vault else "（库没打开）"
        except Exception:
            vault_path = "（库没打开）"

        rows = [
            ("VAULT FILE", vault_path),
            ("ENTRIES", f"{live} 条 · 回收站 {trash} 条"),
            ("LAST BACKUP", self._backup_line()),
        ]
        for i, (label, value) in enumerate(rows):
            self._readout(p, QRect(PANEL.left() + PAD,
                                   PANEL.top() + INFO_TOP + i * INFO_GAP,
                                   PANEL.width() - PAD * 2, INFO_H), label, value)

        self._key(p, self.EXPORT_BTN, "export", "导出加密备份", icon="out", primary=True)
        self._key(p, self.IMPORT_BTN, "import", "从备份导入并合并", icon="in")

        self._note(p, self._msg or "导出的文件没有主密码照样打不开；合并时同 id 取新的、重复的跳过",
                   bad=self._msg_bad)

        self._key(p, self.CLOSE_BTN, "close", "关闭", quiet=True)

    # ---- 导入态 ----
    def _paint_import(self, p: QPainter) -> None:
        self._title(p, "导入并合并", "先校验这个备份的主密码，通过后才往库里合并")

        info = self._stage or {}
        size = info.get("size") or 0
        size_text = f"{size / 1024:.0f} KB" if size >= 1024 else f"{size} B"
        self._readout(p, QRect(PANEL.left() + PAD, PANEL.top() + INFO_TOP,
                               PANEL.width() - PAD * 2, INFO_H),
                      "BACKUP FILE", f"{info.get('name') or '—'}  ·  {size_text}")
        self._readout(p, QRect(PANEL.left() + PAD, PANEL.top() + INFO_TOP + INFO_GAP,
                               PANEL.width() - PAD * 2, INFO_H),
                      "SAVED AT", str(info.get("savedAt") or "—"))

        p.setFont(font_ui(12, 600))
        p.setPen(C_TEXT)
        p.drawText(PANEL.left() + PAD, PANEL.top() + PWD_LABEL_REL,
                   "备份的主密码　必填")
        paint_inset(p, self.PWD_SLOT, depth=3, radius=3)

        if self._msg:
            p.setFont(font_ui(12))
            p.setPen(C_GLOW_RED if self._msg_bad else C_TEXT_DIM)
            p.drawText(QRect(PANEL.left() + PAD, PANEL.top() + MSG_REL,
                             PANEL.width() - PAD * 2, 22),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       self._msg)

        # 合并口径先写明白：这一步是不可撤销的加法，得让人知道会怎么加
        top = PANEL.top() + RULES_REL
        p.setFont(_caps_font(10, 1))
        p.setPen(C_TEXT_OFF)
        p.drawText(PANEL.left() + PAD, top, "MERGE RULES")
        for i, line in enumerate((
            "同 id：留更新时间新的那份",
            "标题和目标都一样的：跳过，不重复堆",
            "对方的删除记录不搬；你本地一条都不删",
        )):
            y = top + 28 + i * 24
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#2E7D5B"))
            p.drawRect(QRect(PANEL.left() + PAD, y - 9, 4, 4))
            p.setFont(font_ui(12))
            p.setPen(C_TEXT_DIM)
            p.drawText(PANEL.left() + PAD + 14, y, line)

        self._key(p, self.CANCEL_BTN, "cancel", "返回", quiet=True)
        self._key(p, self.OK_BTN, "ok", "校验并合并", primary=True)

    # ---- 完成态 ----
    def _paint_done(self, p: QPainter) -> None:
        stats = self._stats or {}
        self._title(p, "合并完成",
                    f"来自 {stats.get('name') or '备份'} · 本地一条都没少")

        card = QRect(PANEL.left() + PAD, PANEL.top() + SUM_REL,
                     PANEL.width() - PAD * 2, SUM_H)
        paint_inset(p, card, depth=3, radius=3)

        cols = [
            ("ADDED", stats.get("added"), "新进来的"),
            ("UPDATED", stats.get("updated"), "换成了新的那份"),
            ("SKIPPED", stats.get("skipped"), "重复或更旧"),
        ]
        col_w = card.width() // 3
        for i in range(1, 3):                       # 竖分隔线先画，别压字
            x = card.left() + i * col_w
            p.setPen(QPen(QColor(8, 10, 12, 190), 1))
            p.drawLine(x, card.top() + 22, x, card.top() + SUM_H - 26)
        for i, (label, value, caption) in enumerate(cols):
            x = card.left() + 22 + i * col_w
            p.setFont(_caps_font(10, 1))
            p.setPen(C_TEXT_OFF)
            p.drawText(x, card.top() + 42, label)

            num = int(value or 0)
            f = font_num(40, 700)
            p.setFont(f)
            p.setPen(C_GLOW if (i < 2 and num) else C_TEXT_DIM)
            text = str(num)
            p.drawText(x, card.top() + 102, text)
            w = QFontMetrics(f).horizontalAdvance(text)
            p.setFont(font_ui(13))
            p.setPen(C_TEXT_DIM)
            p.drawText(x + w + 6, card.top() + 102, "条")

            p.setFont(font_ui(11))
            p.setPen(C_TEXT_OFF)
            p.drawText(x, card.top() + 132, caption)

        live, trash = self._counts()
        self._readout(p, QRect(PANEL.left() + PAD, PANEL.top() + SUM_NOW_REL,
                               PANEL.width() - PAD * 2, INFO_H),
                      "NOW IN VAULT", f"{live} 条 · 回收站 {trash} 条")
        self._readout(p, QRect(PANEL.left() + PAD, PANEL.top() + SUM_FROM_REL,
                               PANEL.width() - PAD * 2, INFO_H),
                      "SOURCE", f"{stats.get('name') or '—'} · {stats.get('savedAt') or '—'}")

        if stats.get("kind") == "csv":
            tail = "CSV 里同站点同账号的会跳过，不覆盖你库里已有的密码"
            if int(stats.get("bad") or 0):
                tail += f"；另有 {int(stats['bad'])} 行没有账号也没有密码，跳过了"
        else:
            tail = "重复的按「标题 + 目标」判，同 id 取更新时间新的那份"
        self._note(p, tail)
        self._key(p, self.DONE_BTN, "done", "完成", primary=True)


# --------------------------------------------------------------------------
# 离屏自测入口：只看外观，跑起来不占屏
#     python screen_io.py --out=shots\io_menu.png
# --------------------------------------------------------------------------
def _render(out: str) -> bool:
    import sys as _sys
    import tempfile
    import uuid

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(_sys.argv)
    app.setStyle("Fusion")
    load_system_fonts()

    # 一律在**演示库的副本**上折腾：自测会往里合并条目，不能弄脏开发用的演示库
    tmp = tempfile.mkdtemp(prefix="pwm-io-shot-")
    vault = None
    try:
        import demo_lib

        src = demo_lib.ensure()
        local_path = os.path.join(tmp, "vault.pvault")
        shutil.copy2(src.path, local_path)
        vault = Vault(local_path)
        vault.load()
        vault.unlock(demo_lib.DEMO_MASTER)
    except Exception as exc:
        print(f"[warn] 演示库不可用：{exc}")
        vault = None

    folder = os.path.dirname(os.path.abspath(out))
    os.makedirs(folder, exist_ok=True)
    base = os.path.splitext(os.path.abspath(out))[0]

    panel = IOPanel(vault)
    panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    panel.open_menu()
    panel.show()
    app.processEvents()
    ok = panel.grab().save(f"{base}_menu.png", "PNG")
    print(f"shot={'ok' if ok else 'FAILED'} -> {base}_menu.png")

    if vault is not None:
        # 真造一份"别人的库"（另一个主密码），让导入态和大读数有真数据可显示
        from demo_lib import seed_entries

        other_path = os.path.join(tmp, "other.pvault")
        other = Vault(other_path)
        other.create("other-pass")
        for item in seed_entries(fmt.now_iso())[:3]:
            other.upsert(item)
        # 再多一条对方独有的，合并后"新增"才不是 0
        fresh = copy.deepcopy(seed_entries(fmt.now_iso())[0])
        fresh.update({"id": uuid.uuid4().hex[:12], "title": "对方独有的一条",
                      "account": "from-other-vault"})
        other.upsert(fresh)
        other.lock()

        panel.stage_import(other_path)
        app.processEvents()
        panel.grab().save(f"{base}_import.png", "PNG")

        panel.confirm_import("other-pass")
        app.processEvents()
        ok = panel.grab().save(f"{base}_done.png", "PNG")
        print(f"shot={'ok' if ok else 'FAILED'} -> {base}_done.png")

    shutil.rmtree(tmp, ignore_errors=True)
    return bool(ok)


def main() -> int:
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "shots", "io.png")
    for a in sys.argv[1:]:
        if a.startswith("--out="):
            out = a[6:]
    return 0 if _render(out) else 1


if __name__ == "__main__":
    raise SystemExit(main())

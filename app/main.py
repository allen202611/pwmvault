"""密码保险柜 原生版 S0 —— 入口。

用法：
    python main.py                       正常打开（真实库；无库时用演示库，主密码 demo123）
    python main.py --demo                强制用演示库
    python main.py --shot out.png        离屏渲染锁屏，不占屏幕（迭代用）
    python main.py --shot-list out.png   离屏渲染列表屏（演示库自动解锁）
"""
from __future__ import annotations

import logging
import os
import re
import sys
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QObject, QPropertyAnimation, QRunnable,
                            QThreadPool, QTimer, Qt, Signal)
from PySide6.QtGui import QColor, QCursor, QPalette
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox, QWidget

# 日志句柄由 applog.setup() 挂在同一条 logger 上，这里只取别名
_LOG = logging.getLogger("pwm")


class _ProbeSignals(QObject):
    """后台探测的回投通道（线程里 emit，主线程排队收）。"""

    done = Signal(object)


class _ProbeJob(QRunnable):
    """把一段只读探测（注册表/文件/sc.exe）丢到线程池跑，别占主线程。"""

    def __init__(self, fn, sig: "_ProbeSignals"):
        super().__init__()
        self._fn = fn
        self._sig = sig

    def run(self) -> None:             # noqa: D401
        try:
            out = self._fn()
        except Exception as _exc:      # noqa: BLE001
            out = {"error": type(_exc).__name__}
        try:
            self._sig.done.emit(out)
        except Exception:              # noqa: BLE001
            pass

WIN_W, WIN_H = 760, 1340

# 局域网自动同步：定时器间隔、变动防抖、失败退避（秒）
LAN_TIMER_INTERVAL_MS = 10000
LAN_DEBOUNCE_SECONDS = 8
LAN_BACKOFF_SECONDS = 300


def _dark_title_bar(win: QWidget) -> None:
    """Win10/11 深色标题栏，避免浅色系统栏配深色内容。"""
    try:
        import ctypes

        hwnd = int(win.winId())
        on = ctypes.c_int(1)
        # DWMWA_USE_IMMERSIVE_DARK_MODE = 20（旧版 19）
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(on), ctypes.sizeof(on)
            ) == 0:
                break
    except Exception:
        pass


def _force_front(win: QWidget) -> None:
    """把窗口顶到 Windows 前台。

    SetForegroundWindow 单独调用会撞前台锁（窗口起来却不接收键盘），
    必须用 AttachThreadInput 挂到当前前台线程再切。
    """
    try:
        import ctypes

        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        hwnd = int(win.winId())
        fg = u.GetForegroundWindow()
        t1 = u.GetWindowThreadProcessId(fg, None)
        t2 = k.GetCurrentThreadId()
        if t1 and t1 != t2:
            u.AttachThreadInput(t2, t1, True)
            u.SetForegroundWindow(hwnd)
            u.BringWindowToTop(hwnd)
            u.AttachThreadInput(t2, t1, False)
        else:
            u.SetForegroundWindow(hwnd)
            u.BringWindowToTop(hwnd)
    except Exception:
        pass


def _apply_palette(app: QApplication) -> None:
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#14161A"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#E6E8EB"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#14161A"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#E6E8EB"))
    app.setPalette(pal)


def app_dir() -> str:
    """程序自己所在目录：打包后是 exe 旁边，源码跑时是 app 目录。"""
    import os
    import sys

    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def portable_home() -> str:
    """便携模式：程序目录旁边放个 portable.txt，库和备份就都留在这儿，换电脑整个拷走。"""
    import os

    base = app_dir()
    if os.path.exists(os.path.join(base, "portable.txt")):
        return os.path.join(base, "data")
    return ""


def real_vault_path() -> str:
    import os

    home = portable_home()
    if home:
        return os.path.join(home, "vault.pvault")
    return os.path.join(os.environ.get("LOCALAPPDATA", ""), "PwmVault", "vault.pvault")


def open_vault(force_demo: bool = False):
    """真实库优先；还没建就返回一个空壳（由界面引导设主密码）；--demo 用演示库。"""
    import os
    import sys

    pwm_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PwmVault")
    if not os.path.isdir(pwm_root) and getattr(sys, "frozen", False):
        pwm_root = os.path.join(getattr(sys, "_MEIPASS", ""), "PwmVault")
    if not os.path.isdir(pwm_root):
        pwm_root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "PwmVault")
    if pwm_root not in sys.path:
        sys.path.insert(0, pwm_root)

    try:
        from pwm.vault import Vault
    except Exception as exc:
        print(f"[warn] pwm 包不可用：{exc}")
        return None

    if not force_demo:
        real = real_vault_path()
        return Vault(real)

    try:
        import demo_lib

        return demo_lib.ensure()
    except Exception as exc:  # 演示库都建不出来就退回纯观感模式
        print(f"[warn] 演示库不可用：{exc}")
        return None


def try_host_unlock_gui(vault) -> str:
    """界面启动时按「托管解锁（给巧手）」把库打开，返回 ok / disabled / already / 失败原因。

    与 `pwm serve` 的 try_host_unlock 同一条规矩：只在开关打开、且 DPAPI 封包
    对得上当前库（vaultId + KDF 指纹）时才开；改过主密码、换了账户或机器，
    一律回落锁屏，绝不静默放行。人手动点「锁定」仍然有效——这里只在启动那一刻试。
    """
    import json as _json
    import os as _os

    if vault is None or not getattr(vault, "exists", False):
        return "no-vault"
    if getattr(vault, "unlocked", False):
        return "already"
    home = _os.path.dirname(getattr(vault, "path", "") or "")
    if not home:
        return "no-home"
    try:
        with open(_os.path.join(home, "config.json"), "r", encoding="utf-8") as fh:
            cfg = _json.load(fh) or {}
    except Exception:                                      # noqa: BLE001
        return "no-config"
    if not isinstance(cfg, dict) or not (cfg.get("hostUnlock") or {}).get("enabled"):
        return "disabled"
    try:
        from pwm import host_unlock as _hu

        if vault.env is None:
            vault.load()
        key, why = _hu.unseal(home, vault.env or {})
        if key is None:
            return why or "unseal-failed"
        vault.unlock_with_key(key)
    except Exception as exc:                               # noqa: BLE001
        return f"{exc.__class__.__name__}: {exc}"
    return "ok"


def auto_unlock_for_agent(win) -> str:
    """Agent 来敲门时静默解锁（自动锁定之后用），并把界面切回列表屏。

    和启动时那次走同一条判据：托管解锁开关 + 封包对得上；对不上就回落锁屏，
    绝不静默放行。人手动点「锁定」仍然有效——那条路关的是库，这里只是
    在下一个 Agent 请求到来时按封包再开一次。
    """
    state = try_host_unlock_gui(getattr(win, "vault", None))
    _LOG.info("Agent 静默解锁：%s", state)
    if state == "ok":
        try:
            win._lock.show_ok()
            win.show_list(animate=False)
        except Exception as exc:                           # noqa: BLE001
            log.warning("Agent 静默解锁后没切到列表屏：%s", exc)
    return state


# 多身份选择菜单：跟保险柜一个色系，字够大（低视力用户也要看清）
IDENTITY_MENU_QSS = (
    "QMenu{background:#14171B;color:#E6E8EB;border:1px solid #2E333B;padding:4px;}"
    "QMenu::item{padding:7px 18px;border-radius:3px;font-size:14px;}"
    "QMenu::item:selected{background:#1E2A24;color:#4DFFA6;}"
    "QMenu::item:disabled{color:#8A9099;}")


class AppWindow(QWidget):
    """锁屏 → 列表屏。门开用"从下方推上来"，不用淡入淡出（反网页）。"""

    def __init__(self, vault) -> None:
        super().__init__()
        self.setWindowTitle("密码保险柜")
        self.setFixedSize(WIN_W, WIN_H)
        self.setStyleSheet("background:#14161A;")

        self.vault = vault
        self._primary_path = (vault.path if vault is not None else real_vault_path())
        self._vault_pool = {}
        self._fails = 0
        self._last_autolock = 5   # 锁屏态读不到库内设置，用上次已知值顶着
        self._list = None
        self._tray = None
        self._quitting = False
        self._clip = ""
        self._auth_until = 0.0      # 5 分钟免重输窗口（秒级时间戳），不存主密码
        self._idle_warned = False     # 这一轮空转是否已经报过「快锁了」
        self._exp_warned = False      # 这一轮解锁是否已经报过到期
        self._purged = False          # 这一轮解锁是否已经清过回收站
        self._health = None           # 最近一次自检结果
        self._idle = None
        self._edit = None
        self._edit_id = None
        self._settings = None
        self._link_running = False
        self._master = None
        self._create = None
        self._io = None
        self._trash = None
        self._history = None
        self._audit = None
        self._backup = None
        self._sync = None
        self._support = None
        self._recover = None
        self._profile = None
        self._files = None            # 文件加密屏
        self._photo_viewer = None     # 全屏看大图
        self._photo_ctx = None        # 大图当前挂在哪条目上
        self._lan_timer = QTimer(self)
        self._lan_timer.setInterval(LAN_TIMER_INTERVAL_MS)
        self._lan_timer.timeout.connect(self._lan_tick)
        self._lan_mtime = 0.0
        self._lan_dirty_at = 0.0               # 库最近一次变动的时刻（monotonic）
        self._lan_fail_until = 0.0             # 对端不在时退避，别每 10 秒撞一次
        self._lan_auto_running = False
        self._lan_auto_quiet = False
        self._lan_from_tray = False
        self._lan_warned = False
        self._last_touch_push = 0.0
        self._idle_tick = 0            # 1 秒一跳，每 10 跳才去查一次外部改动
        self._locking_by_idle = False  # 自动锁定只走一次，别连环调 back_to_lock
        self._lock_timer = None        # 到点后 0.6 秒真回锁，期间动一下还能撤
        self._hotkey_on = False
        self._hotkey_at = 0.0
        self._fill_at = 0.0
        self._fill_busy = False
        self._hotkey_timer = QTimer(self)
        self._hotkey_timer.setInterval(120)
        self._hotkey_timer.timeout.connect(self._poll_hotkey)
        # 一键填入的全局热键（Ctrl+Shift+V）跟锁定热键共用一个探针表
        self._hotkey_timer.start()
        _app = QApplication.instance()
        if _app is not None:
            _app.installEventFilter(self)

        from screen_lock import LockScreen

        try:
            from shell import vault_icon

            self.setWindowIcon(vault_icon(32))
        except Exception:
            pass

        self._lock = LockScreen(self)
        self._lock.setGeometry(0, 0, WIN_W, WIN_H)
        self._lock.unlocked.connect(self._try_unlock)
        self._lock.recovery.connect(self._try_unlock_recovery)
        self._lock.new_vault.connect(lambda: self.open_create_master(new_only=True))
        self._lock.quick_unlock.connect(self._on_quick_unlock)
        self._lock.prefs.connect(self.open_lock_prefs)
        self._lock.phone_code.connect(self._on_phone_code)
        self._quick_panel = None
        self._apply_lock_prefs()
        self._lock.show()

        # 颗粒只留在背景绘制里（paint_panel / paint_door 自带材质）。
        # 原来这里还有一层"永远压在最上面"的噪点覆盖窗，alpha 30，
        # 但它把文字也一起颗粒化了（低视力用户反馈"字发虚、像蒙了层沙"），
        # 整层撤掉：文字直接落在干净的面板上，背景纹理不受影响。

    # ---- 解锁 ----
    def _apply_lock_prefs(self) -> None:
        """锁屏要用的两样东西：明文密码提示 + 有没有救援码。"""
        try:
            import i18n

            self._lock.set_hint(str(i18n.get_pref("hint", "") or ""))
        except Exception:
            pass
        try:
            ok = False
            if self.vault is not None:
                if self.vault.env is None and self.vault.exists:
                    self.vault.load()
                ok = self.vault.has_recovery
            self._lock.set_recovery_available(ok)
        except Exception:
            pass
        try:
            import vaults as _vs

            self._lock.set_vault_count(len(_vs.all_vaults(self._primary_path)))
        except Exception:
            pass
        self._refresh_lock_quick()

    # ---- 快捷解锁（Windows Hello / NFC / 手机验证器 / 语音）----
    # 安全模型：通道只解开「本机 DPAPI 包裹的库密钥」，信封一个字节不动，
    # 主密码与救援码永远是后备。
    def _toast(self, msg: str) -> None:
        try:
            if self._list is not None:
                self._list.toast(msg)
        except Exception:
            pass

    def _quick_mgr(self):
        try:
            import unlock_extra

            return unlock_extra.manager()
        except Exception:
            return None

    def _quick_states(self) -> dict:
        """不探测硬件的状态（探测要起 PowerShell，不能放在界面线程里跑）。"""
        mgr = self._quick_mgr()
        out = {}
        for ch in ("hello", "nfc", "phone", "voice"):
            try:
                out[ch] = mgr.state_quick(ch) if mgr is not None else {}
            except Exception:
                out[ch] = {}
        return out

    def _refresh_lock_quick(self) -> None:
        try:
            self._lock.set_quick_channels(self._quick_states())
        except Exception:
            pass

    def _on_quick_unlock(self, channel: str) -> None:
        """锁屏点了快捷入口。手机通道先切到验证码输入态，其余当场取因子。"""
        mgr = self._quick_mgr()
        if mgr is None or self.vault is None:
            self._lock.show_error("快捷解锁不可用")
            return
        if self.vault.env is None and self.vault.exists:
            try:
                self.vault.load()
            except Exception:
                self._lock.show_error("库文件读不出来")
                return
        if channel == "phone":
            self._lock.ask_phone()
            return
        ctx = {"vault": self.vault}
        try:
            import unlock_extra

            if channel == "hello":
                ok, why = unlock_extra.hello_request()
                if not ok:
                    self._lock.show_error(why[:18])
                    return
                ctx["consent_ok"] = True
            elif channel == "nfc":
                uid = unlock_extra.read_nfc_uid()
                if not uid:
                    self._lock.show_error("没读到卡")
                    return
                ctx["card_uid"] = uid
            elif channel == "voice":
                ok, why = unlock_extra.voice_request()
                if not ok:
                    self._lock.show_error(why[:18])
                    return
                ctx["voice_ok"] = True
            else:
                self._lock.show_error("未知通道")
                return
        except Exception as exc:
            self._lock.show_error(str(exc)[:18] or "取因子失败")
            return
        self._finish_quick_unlock(channel, ctx)

    def _on_phone_code(self, code: str) -> None:
        mgr = self._quick_mgr()
        if mgr is None or self.vault is None:
            return
        if self.vault.env is None and self.vault.exists:
            try:
                self.vault.load()
            except Exception:
                self._lock.show_error("库文件读不出来")
                return
        self._finish_quick_unlock("phone", {"vault": self.vault, "code": code})

    def _finish_quick_unlock(self, channel: str, ctx: dict) -> None:
        mgr = self._quick_mgr()
        try:
            ok, key, reason = mgr.try_unlock(channel, **ctx)
        except Exception as exc:
            ok, key, reason = False, None, str(exc)[:18]
        if not ok or key is None:
            try:
                mgr.audit_result(self.vault, channel, False)
            except Exception:
                pass
            self._lock.show_error(reason or "快捷解锁失败")
            if self._lock._mode == "phone":
                self._lock._toggle_mode("master")
            self._refresh_lock_quick()
            return
        try:
            mgr.unlock_with_key(self.vault, key)
        except Exception as exc:
            self._lock.show_error(f"开库失败：{exc}"[:18])
            self._lock._toggle_mode("master")
            return
        try:
            mgr.audit_result(self.vault, channel, True)
        except Exception:
            pass
        self._fails = 0
        self._after_unlock()

    # ---- 快捷解锁的设置面板 ----
    def open_quick(self) -> None:
        if self._quick_panel is None:
            from screen_settings import QuickUnlockPanel

            self._quick_panel = QuickUnlockPanel(self)
            self._quick_panel.quick_enable.connect(self._quick_enable)
            self._quick_panel.quick_disable.connect(self._quick_disable)
            self._quick_panel.cancelled.connect(self._close_quick)
        self._quick_panel.load_quick(self._quick_states())
        self._quick_panel.setGeometry(0, 0, WIN_W, WIN_H)
        self._quick_panel.show()
        self._quick_panel.raise_()
        self._quick_panel.setFocus()

    def _close_quick(self) -> None:
        if self._quick_panel is not None:
            self._quick_panel.hide()
        if self._settings is not None and self._settings.isVisible():
            self._settings.setFocus()
        elif self._list is not None:
            self._list.setFocus()

    def _quick_enable(self, channel: str) -> None:
        """开启通道：5 分钟内核对过主密码就免重输，否则回锁屏核对。"""
        import time as _t

        mgr = self._quick_mgr()
        if mgr is None or self.vault is None or not self.vault.unlocked:
            self._toast("先解锁再设置快捷解锁")
            return
        if _t.time() >= self._auth_until:
            self._close_quick()
            self._close_settings()
            try:
                self._lock._toggle_mode("master")
                self._lock._door.clear()
                self._lock.show()
                self._lock.raise_()
                self._lock.setFocus()
            except Exception:
                pass
            self._toast("开启快捷解锁前请先核对主密码")
            return
        try:
            res = mgr.enable(channel, self.vault.key, None, vault=self.vault)
        except Exception as exc:
            res = {"ok": False, "reason": str(exc)[:40]}
        if not res.get("ok"):
            self._toast(f"没开启：{res.get('reason') or '未知原因'}")
        else:
            otpauth = res.get("otpauth")
            if otpauth:
                # 绑定码只给这一次：进剪贴板，按剪贴板设置的秒数清空
                try:
                    QApplication.clipboard().setText(otpauth)
                    self._clip = otpauth
                    secs = self._clip_seconds()
                    QTimer.singleShot(secs * 1000, self._clear_clip)
                    self._toast(f"已开启 · 绑定码已复制（{secs} 秒后清空），导入手机验证器")
                except Exception:
                    self._toast("已开启 · 绑定码没复制成功，请重开一次")
            else:
                self._toast("已开启")
        if self._quick_panel is not None:
            self._quick_panel.load_quick(self._quick_states())
        self._refresh_lock_quick()
        try:
            self.vault.audit("quick_unlock", channel,
                             "on" if res.get("ok") else "fail")
            self.vault.save()
        except Exception:
            pass

    def _quick_disable(self, channel: str) -> None:
        mgr = self._quick_mgr()
        if mgr is None:
            return
        try:
            mgr.disable(channel)
            self._toast("已吊销，这个方式再也解不开本机这份库")
        except Exception as exc:
            self._toast(f"吊销失败：{exc}")
        if self._quick_panel is not None:
            self._quick_panel.load_quick(self._quick_states())
        self._refresh_lock_quick()
        try:
            self.vault.audit("quick_unlock", channel, "off")
            self.vault.save()
        except Exception:
            pass

    def _after_unlock(self) -> None:
        """主密码/救援码两条路解锁成功后的共同收尾。"""
        # 解锁了才知道设置里开没开锁定快捷键
        try:
            self.apply_hotkey(bool((self.vault.data.get("settings") or {}).get("hotkey")))
        except Exception:
            pass
        self._refresh_lock_meta()
        self._apply_lock_prefs()
        self._lock.show_ok()
        # 解锁了才开始盯着库文件（自动同步靠它）
        self._lan_mtime = 0.0
        self._lan_dirty_at = 0.0
        self._lan_fail_until = 0.0
        self._lan_warned = False
        self._lan_timer.start()
        QTimer.singleShot(260, self.show_list)

    def _try_unlock_recovery(self, code: str) -> None:
        if self.vault is None or not self.vault.exists:
            self._lock.show_error("还没有库")
            return
        try:
            self.vault.unlock_with_recovery(code)
        except Exception as exc:
            msg = str(exc) or "救援码不对"
            if "没设救援码" in msg:
                msg = "这个库没设救援码"
            try:
                self.vault.audit("unlock", "vault", "recovery-fail")
            except Exception:
                pass
            self._lock.show_error(msg)
            return
        try:
            self.vault.audit("unlock", "vault", "recovery-ok")
        except Exception:
            pass
        self._fails = 0
        self._after_unlock()

    def _vault_for(self, path: str):
        """同一个文件只用一个 Vault 实例，换来换去状态不会打架。"""
        import os

        key = os.path.abspath(path)
        v = self._vault_pool.get(key)
        if v is None:
            from pwm.vault import Vault

            v = Vault(key)
            v.attach_mirror(_shared_mirror())
            self._vault_pool[key] = v
        return v

    def _other_vaults(self):
        """除了当前库以外的库（用来查重密码）。"""
        import vaults as _vs

        out = []
        cur = self.vault.path if self.vault is not None else ""
        for p in _vs.all_vaults(self._primary_path):
            if cur and p == cur:
                continue
            try:
                out.append(self._vault_for(p))
            except Exception:
                pass
        return out

    def _password_used_by_other(self, pwd: str) -> str:
        """这个密码是不是已经被别的库占了。占着就返回那个库的名字。"""
        for v in self._other_vaults():
            try:
                if v.env is None:
                    v.load()
                if v.verify_master(pwd):
                    return v.display_name or "另一个保险柜"
            except Exception:
                continue
        return ""

    def _try_unlock(self, pwd: str) -> None:
        import vaults as _vs

        if self.vault is None:
            self._lock.show_ok()
            QTimer.singleShot(240, self.show_list)
            return

        if not _vs.all_vaults(self._primary_path):
            self._lock.show_error("这个库还没建，先设主密码")
            QTimer.singleShot(200, self.open_create_master)
            return

        # 按密码进库：谁的主密码对上就进谁的
        hit = None
        for path in _vs.try_order(self._primary_path):
            v = self._vault_for(path)
            try:
                if not v.exists:
                    continue
                v.load()
                v.unlock(pwd)
            except Exception:
                continue
            hit = v
            break

        if hit is not None:
            # 解锁成功：开 5 分钟免重输窗口（看卡号 / 显形不再反复要主密码）
            import time as _t
            self._auth_until = _t.time() + 300

        if hit is None:
            self._fails += 1
            try:
                if self.vault.exists:
                    self.vault.audit("unlock", "vault", "fail")
            except Exception:
                pass
            msg = ("连续错 3 次 · 已记入审计" if self._fails >= 3
                   else "主密码不对，请重试")
            self._lock.show_error(msg)
            return

        if hit is not self.vault:
            try:
                if self.vault.exists:
                    self.vault.lock()
            except Exception:
                pass
            self.vault = hit
        try:
            _vs.mark_last(self._primary_path, hit.path)
        except Exception:
            pass
        self._fails = 0
        try:
            self.vault.audit("unlock", "vault", "ok")
        except Exception:
            pass
        self._after_unlock()

    def show_list(self, animate: bool = True) -> None:
        if self._list is None:
            from screen_list import ListScreen

            entries = self.vault.entries() if self.vault is not None else []
            try:
                self._list = ListScreen(self, entries=entries)
            except TypeError:
                self._list = ListScreen(self)
            self._list.locked.connect(self.back_to_lock)
            self._list.copy_entry.connect(self._copy_entry)
            self._list.open_site.connect(self._open_site)
            self._list.copy_account.connect(self._copy_account)
            self._list.copy_totp.connect(self._copy_totp)
            self._list.copy_card.connect(self._copy_card)
            self._list.backup_now.connect(self._backup_now)
            self._list.toggle_fav.connect(self._toggle_fav)
            self._list.new_item.connect(self.open_new_entry)
            self._list.settings.connect(self.open_settings)
            self._list.io_panel.connect(self.open_io)
            self._list.item_edit.connect(self.open_edit_entry)
            self._list.item_delete.connect(self._delete_entry)
            self._list.reveal_entry.connect(self._reveal_entry)
            self._list.item_history.connect(self.open_history)
            self._list.fill_entry.connect(self._fill_entry)
            for _sig, _slot in (("copy_doc", "_copy_doc_field"),
                                ("photo_open", "_open_entry_photo"),
                                ("ocr_again", "_ocr_again")):
                _s = getattr(self._list, _sig, None)
                if _s is not None:                   # s8：证件屏三个新入口
                    _s.connect(getattr(self, _slot))
            self._list.vault_rename.connect(self.open_profile)
            _bc = getattr(self._list, "backer_clicked", None)
            if _bc is not None:
                _bc.connect(self.open_backer)
            self._start_idle_watch()
        if self.vault is not None:
            self._list.set_vault_profile(
                str(getattr(self.vault, "display_name", "") or ""),
                str(getattr(self.vault, "display_color", "green") or "green"))
        else:
            self._list.set_vault_profile("", "green")
        self._apply_backer()
        self._start_idle_watch()        # 每次解锁都重启，锁过一次也能再自动锁
        self._list.setGeometry(0, 0, WIN_W, WIN_H)
        self._list.show()
        self._lock.hide()
        self._list.setFocus()
        self._refresh_meta()
        if animate:
            self._slide_in(self._list)
        QTimer.singleShot(0, lambda: _force_front(self))
        # 解锁后先清一次回收站里放太久的（30 天），再谈到期
        if not getattr(self, "_purged", False):
            self._purged = True
            QTimer.singleShot(300, self._purge_trash_if_due)
            QTimer.singleShot(420, self._self_check)
        # 到期提醒：只在"这次解锁后第一次进列表"说一次，别每次切屏都喊
        if not getattr(self, "_exp_warned", False):
            self._exp_warned = True
            QTimer.singleShot(560, self._warn_expiring)

    def _warn_expiring(self) -> None:
        """解锁后扫一遍到期日：有过期或 30 天内的，用一条 toast 报告数量。"""
        if self._list is None or self.vault is None or not self.vault.unlocked:
            return
        try:
            from expiry import days_left

            expired = soon = 0
            for e in self.vault.entries():
                d = days_left(e.get("expiresAt"))
                if d is None:
                    continue
                if d < 0:
                    expired += 1
                elif d <= 30:
                    soon += 1
        except Exception:
            return
        if not (expired or soon):
            return
        parts = []
        if expired:
            parts.append(f"{expired} 条已过期")
        if soon:
            parts.append(f"{soon} 条 30 天内到期")
        try:
            self._list.toast(" · ".join(parts) + "，列表里带小牌")
        except Exception:
            pass

    def _backup_age_text(self) -> str:
        """最近一次滚动备份距今，用文件 mtime 算，不解库。"""
        try:
            files = sorted(Path(self.vault.backup_dir).glob("vault-*.pvault"))
            if not files:
                return "—"
            import time as _t

            age = _t.time() - files[-1].stat().st_mtime
            if age < 60:
                return "刚刚"
            if age < 3600:
                return f"{max(1, int(age // 60))} 分钟前"
            if age < 86400:
                return f"{int(age // 3600)} 小时前"
            return f"{int(age // 86400)} 天前"
        except Exception:
            return "—"

    def _refresh_meta(self) -> None:
        """底部仪表的真数据：自动锁定分钟、上次备份距今。"""
        if self._list is not None:
            self._list.set_meta(autolock_min=self._autolock_minutes(),
                                backup_text=self._backup_age_text())
        self._refresh_lock_meta()

    def _refresh_lock_meta(self) -> None:
        """锁屏那三条仪表也吃真数据（未解锁也能读备份时间）。"""
        if self._lock is None:
            return
        try:
            self._lock.set_meta(backup_text=self._backup_age_text(),
                                autolock_min=self._last_autolock)
        except Exception:
            pass

    # ---- S1：复制 / 打开 / 自动锁 ----
    def _pick_identity(self, ent: dict):
        """一条有多种登录方式时，让用户点和用哪种；只有一种就直接用（不问）。

        返回 {"kind","value","password"}；用户关掉菜单返回 None，调用方放弃本次动作。
        """
        import logins as _lg

        items = _lg.of(ent or {})
        if len(items) <= 1:
            return items[0] if items else None
        menu = QMenu(self)
        menu.setStyleSheet(IDENTITY_MENU_QSS)
        head = menu.addAction(f"这条有 {len(items)} 种登录方式，选用哪个")
        head.setEnabled(False)
        menu.addSeparator()
        triples = []
        for it in items:
            act = menu.addAction(f"{it.get('kind') or '账号'}　{it.get('value') or '（没账号）'}")
            triples.append((act, it))
        chosen = menu.exec(QCursor.pos())
        for act, it in triples:
            if act == chosen:
                return it
        return None

    def _copy_entry(self, entry_id: str) -> None:
        try:
            ent = self.vault.get(entry_id) if self.vault is not None else None
        except Exception:
            ent = None
        which = self._pick_identity(ent)
        if which is None:
            return
        import logins as _lg
        pwd = _lg.password_for(ent, which)
        if not pwd:
            self._list.toast("这条没有密码")
            return
        QApplication.clipboard().setText(pwd)
        self._clip = pwd
        secs = self._clip_seconds()
        QTimer.singleShot(secs * 1000, self._clear_clip)
        try:
            self.vault.mark_used(entry_id)
            self.vault.save()
        except Exception:
            pass
        self._list.toast(f"密码已复制，{secs} 秒后自动清除")

    def _copy_account(self, entry_id: str) -> None:
        """复制账号。和密码一样限时清剪贴板、一样算"用过"。"""
        try:
            ent = self.vault.get(entry_id) if self.vault is not None else None
        except Exception:
            ent = None
        tmpl = (ent or {}).get("template") or "login"
        # 银行卡：账号槽存的是掩码，点「看全部」才走二次确认；这里不发明文
        if tmpl == "card":
            if self._list is not None:
                self._list.toast("银行卡卡号请点「看全部」核对")
            return
        which = self._pick_identity(ent)
        if which is None:
            return
        user = str(which.get("value") or "")
        if not user.strip():
            if self._list is not None:
                self._list.toast("这条没记账号")
            return
        QApplication.clipboard().setText(user)
        self._clip = user
        secs = self._clip_seconds()
        QTimer.singleShot(secs * 1000, self._clear_clip)
        try:
            self.vault.mark_used(entry_id)
            self.vault.audit("copy", (ent or {}).get("title", ""), "account")
            self.vault.save()
        except Exception:
            pass
        if self._list is not None:
            self._list.toast(f"账号已复制：{user}（{secs} 秒后清剪贴板）")

    def _copy_card(self, entry_id: str) -> None:
        """复制完整银行卡卡号：先过二次确认（主密码 / 5 分钟免重输），
        通过才把明文放进剪贴板并走 30 秒限时清空；CVV 不复制、不进剪贴板。"""
        if self.vault is None or not self.vault.unlocked:
            return
        try:
            ent = self.vault.get(entry_id)
        except Exception:
            ent = None
        card = (ent or {}).get("card") or {}
        number = re.sub(r"\s+", "", str(card.get("number") or ""))
        if not number:
            if self._list is not None:
                self._list.toast("这条没记卡号")
            return
        # 二次确认：免重输窗口内直接放行；否则请核对主密码（复用锁屏面板）
        import time as _t
        if _t.time() >= self._auth_until:
            if self._lock is not None:
                self._lock._toggle_mode("master")
                self._lock._door.clear()
                self._lock.show()
                self._lock.raise_()
                self._lock.setFocus()
            if self._list is not None:
                self._list.toast("看卡号前请核对主密码")
            return
        if self._auth_ok(""):
            QApplication.clipboard().setText(number)
            self._clip = number
            secs = self._clip_seconds()
            QTimer.singleShot(secs * 1000, self._clear_clip)
            try:
                self.vault.mark_used(entry_id)
                self.vault.audit("copy", (ent or {}).get("title", ""), "card")
                self.vault.save()
            except Exception:
                pass
            if self._list is not None:
                self._list.toast(f"完整卡号已复制（{secs} 秒后清剪贴板）")
        else:
            if self._list is not None:
                self._list.toast("未通过核对，卡号未复制")

    def _copy_totp(self, entry_id: str) -> None:
        """复制两步验证码。码 30 秒就换，剪贴板按设置的秒数清。"""
        try:
            ent = self.vault.get(entry_id) if self.vault is not None else None
        except Exception:
            ent = None
        secret = str((ent or {}).get("totp") or "").strip()
        if not secret:
            if self._list is not None:
                self._list.toast("这条没记两步验证密钥")
            return
        try:
            from totp import now_code

            code, left = now_code(secret)
        except Exception:
            if self._list is not None:
                self._list.toast("这条的密钥读不出来，回去改一下")
            return
        QApplication.clipboard().setText(code)
        self._clip = code
        secs = self._clip_seconds()
        QTimer.singleShot(secs * 1000, self._clear_clip)
        try:
            self.vault.mark_used(entry_id)
            self.vault.audit("copy", (ent or {}).get("title", ""), "totp")
            self.vault.save()
        except Exception:
            pass
        if self._list is not None:
            self._list.toast(f"验证码已复制：{code}（还剩 {left} 秒）")

    def _toggle_fav(self, entry_id: str) -> None:
        """Ctrl+D：收藏夹一行，改完立刻存库并刷新列表（列表要重画那颗星）。"""
        try:
            ent = self.vault.get(entry_id) if self.vault is not None else None
        except Exception:
            ent = None
        if not ent:
            return
        now_fav = not bool(ent.get("fav"))
        ent = dict(ent)
        ent["fav"] = now_fav
        try:
            self.vault.upsert(ent)
            self.vault.save()
        except Exception:
            if self._list is not None:
                self._list.toast("没存上，稍后再试")
            return
        if self._list is not None:
            self._list.set_entries(self.vault.entries())
            self._list.toast("已收藏，列表上带 ★" if now_fav else "已取消收藏")

    def _backup_now(self) -> None:
        """Ctrl+B：马上存一次（save 会先滚动备份旧版本），再报个时间。"""
        if self.vault is None or not self.vault.unlocked:
            return
        try:
            self.vault.save()
            self._refresh_meta()
            n = len(sorted(Path(self.vault.backup_dir).glob("vault-*.pvault")))
        except Exception:
            if self._list is not None:
                self._list.toast("备份没成，看看磁盘空间")
            return
        if self._list is not None:
            self._list.toast(f"已备份（共 {n} 份历史）")

    def _clip_seconds(self) -> int:
        try:
            v = int((self.vault.data.get("settings") or {}).get("clipboardSeconds") or 30)
        except Exception:
            v = 30
        return max(5, min(600, v))

    def _clear_clip(self) -> None:
        """只清自己放进去的那份，别动用户后来复制的东西。"""
        cb = QApplication.clipboard()
        if self._clip and cb.text() == self._clip:
            cb.clear()
        self._clip = ""

    def _open_site(self, domain: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        url = domain if "://" in domain else f"https://{domain}"
        QDesktopServices.openUrl(QUrl(url))

    def _autolock_minutes(self) -> int:
        try:
            m = int((self.vault.data.get("settings") or {}).get("autolockMinutes") or 5)
        except Exception:
            m = self._last_autolock
        self._last_autolock = m
        return m

    def _autolock_label(self) -> str:
        return f"{self._autolock_minutes()} 分钟无操作就自动锁"

    def _start_idle_watch(self) -> None:
        """1 秒一跳：仪表上的倒计时和到点锁定都由它驱动，别再有第二个口径。"""
        if self._idle is None:
            self._idle = QTimer(self)
            self._idle.setInterval(1000)
            self._idle.timeout.connect(self._check_idle)
        self._idle_tick = 0
        self._locking_by_idle = False
        self._idle.start()
        self._check_idle()          # 立刻摆正读数，别等第一秒

    def _publish_autolock(self, left: int | None) -> None:
        if self._list is None:
            return
        try:
            self._list.set_autolock_left(left)
        except Exception:
            pass

    def _check_idle(self) -> None:
        """每 1 秒：先把倒计时算出来给仪表，再判断该不该锁。

        这里任何一步出错都只丢这一步，绝不像以前那样整段 try/pass 把
        “到点锁定”一起吃掉。
        """
        v = self.vault

        def _pub(sec):
            """把读数推给仪表；测试桩没有这个方法时静默跳过，不影响锁定。"""
            fn = getattr(self, "_publish_autolock", None)
            if fn is not None:
                try:
                    fn(sec)
                except Exception:
                    pass

        if v is None or not v.unlocked:
            _pub(None)
            return
        if getattr(self, "_locking_by_idle", False):
            return
        try:
            minutes = int(self._autolock_minutes())
        except Exception:
            minutes = int(getattr(self, "_last_autolock", 5) or 5)
        try:
            left = int(minutes * 60 - int(v.idle_seconds()))
        except Exception:
            return
        if left < 0:
            left = 0
        _pub(left)

        if left <= 0:
            self._locking_by_idle = True
            if self._list is not None:
                try:
                    self._list.toast("太久没动，已自动锁定")
                except Exception:
                    pass
            if getattr(self, "_lock_timer", None) is None:
                self._lock_timer = QTimer(self)
                self._lock_timer.setSingleShot(True)
                self._lock_timer.setInterval(600)
                self._lock_timer.timeout.connect(self.back_to_lock)
            self._lock_timer.start()
            return

        if left <= 60:
            if not self._idle_warned and self._list is not None:
                self._idle_warned = True
                try:
                    self._list.toast(f"还有 {left} 秒自动锁定，动一下就不锁")
                except Exception:
                    pass
        else:
            self._idle_warned = False

        # 外部改动检查每 10 秒一次就够，出错也不牵连上面
        self._idle_tick = getattr(self, "_idle_tick", 0) + 1
        if self._idle_tick % 10 == 0:
            try:
                self._check_external()
            except Exception:
                pass

    # ---- S1：建库（第一个，或者再建一个给别人用） ----
    def open_create_master(self, new_only: bool = False) -> None:
        import vaults as _vs

        if self.vault is None:
            return
        exists = bool(_vs.all_vaults(self._primary_path))
        if not new_only and self.vault.exists:
            return
        if new_only:
            self._create_target = _vs.new_vault_path(self._primary_path)
        else:
            self._create_target = self.vault.path if not exists else _vs.new_vault_path(
                self._primary_path)
        if self._create is None:
            from screen_master import ChangeMasterPanel

            self._create = ChangeMasterPanel(self, mode="create")
            self._create.submitted.connect(self._do_create_master)
            self._create.cancelled.connect(self.close_create_master)
        self._create.reset()
        self._create.setGeometry(0, 0, WIN_W, WIN_H)
        self._create.show()
        self._create.raise_()
        self._create.focus_first()

    def close_create_master(self) -> None:
        if self._create is not None:
            self._create.hide()
        self._lock.show_error("先定一个主密码")
        self._lock.show()
        QTimer.singleShot(0, self.focus_current)

    def _do_create_master(self, _cur: str, pwd: str) -> None:
        from PySide6.QtCore import Qt as _Qt
        from PySide6.QtWidgets import QApplication as _QApp

        import vaults as _vs

        _QApp.setOverrideCursor(_Qt.CursorShape.WaitCursor)
        _QApp.processEvents()
        # 两个库不能同一个密码，不然"按密码进库"分不清是谁
        try:
            used = self._password_used_by_other(pwd)
        except Exception:
            used = ""
        if used:
            _QApp.restoreOverrideCursor()
            if self._create is not None:
                self._create.fail(f"这个主密码已经是「{used}」的了，请换一个")
            return
        target = getattr(self, "_create_target", "") or self.vault.path
        try:
            v = self._vault_for(target)
            if v.exists:
                target = _vs.new_vault_path(self._primary_path)
                v = self._vault_for(target)
            v.create(pwd)
            v.unlock(pwd)
            v.audit("vault", "create", "ok")
        except Exception as exc:
            _QApp.restoreOverrideCursor()
            if self._create is not None:
                self._create.fail(str(exc) or "建不了库，检查一下磁盘权限")
            return
        _QApp.restoreOverrideCursor()
        try:
            self.vault = v
            _vs.ensure_registered(self._primary_path)
            _vs.mark_last(self._primary_path, v.path)
        except Exception:
            self.vault = v
        if self._create is not None:
            self._create.hide()
        self._lock.show_ok()
        QTimer.singleShot(240, self.show_list)

    # ---- S1：改主密码 ----
    def open_change_master(self) -> None:
        if self._master is None:
            from screen_master import ChangeMasterPanel

            self._master = ChangeMasterPanel(self)
            self._master.submitted.connect(self._do_change_master)
            self._master.cancelled.connect(self._close_change_master)
        self._master.reset()
        self._master.setGeometry(0, 0, WIN_W, WIN_H)
        self._master.show()
        self._master.raise_()
        self._master.focus_first()

    def _close_change_master(self) -> None:
        if self._master is not None:
            self._master.hide()
        if self._list is not None:
            self._list.setFocus()

    def _do_change_master(self, cur: str, new: str) -> None:
        from PySide6.QtCore import Qt as _Qt
        from PySide6.QtWidgets import QApplication as _QApp

        _QApp.setOverrideCursor(_Qt.CursorShape.WaitCursor)
        _QApp.processEvents()
        try:
            self.vault.change_master(cur, new)
            self.vault.audit("master", "change", "ok")
        except Exception as exc:
            _QApp.restoreOverrideCursor()
            msg = str(exc) or "改不了，稍后再试"
            if self._master is not None:
                self._master.fail(msg)
            return
        _QApp.restoreOverrideCursor()
        self._close_change_master()
        if self._list is not None:
            self._list.toast("主密码已改，旧密码立刻失效")

    # ---- S1：导入导出 ----
    def open_io(self) -> None:
        if self._io is None:
            from screen_io import IOPanel

            self._io = IOPanel(self.vault, self)
            self._io.closed.connect(self._close_io)
            self._io.exported.connect(self._io_exported)
            self._io.imported.connect(self._io_imported)
        else:
            self._io.set_vault(self.vault)
        self._io.setGeometry(0, 0, WIN_W, WIN_H)
        self._io.open_menu()
        self._io.show()
        self._io.raise_()
        self._io.setFocus()

    def _close_io(self) -> None:
        if self._io is not None:
            self._io.hide()
        if self._list is not None:
            self._list.setFocus()

    def _io_exported(self, path: str) -> None:
        name = Path(path).name
        if self._list is not None:
            self._list.toast(f"已导出 · {name}")
        self._refresh_meta()

    def _io_imported(self, stats: dict) -> None:
        try:
            if self._list is not None:
                self._list.set_entries(self.vault.entries())
        except Exception:
            pass
        self._refresh_meta()
        if self._list is not None:
            self._list.toast(
                f"合并完成 · 新增 {stats.get('added', 0)} · "
                f"更新 {stats.get('updated', 0)} · 跳过 {stats.get('skipped', 0)}"
            )

    # ---- S1：设置 ----
    # 打开耗时埋点（0.7.19：用户反馈"点设置卡半天"——先量再改）
    def _perf_begin(self, tag: str) -> None:
        import time as _t

        self._perf_tag = tag
        self._perf_t0 = _t.perf_counter()
        self._perf_marks = [("点击", 0.0)]

    def _perf_mark(self, label: str) -> None:
        import time as _t

        if getattr(self, "_perf_t0", None) is None:
            return
        self._perf_marks.append((label, (_t.perf_counter() - self._perf_t0) * 1000.0))

    def _perf_flush(self) -> None:
        """首帧画出来后收尾，把每段毫秒数写进日志（重复调用只认第一次）。

        首帧一到就把延后的"填数字"排到下一拍——保证用户先看到界面再看到数据，
        而不是对着空窗等磁盘。
        """
        marks = getattr(self, "_perf_marks", None)
        if not marks or getattr(self, "_perf_t0", None) is None:
            return
        import time as _t

        marks.append(("首帧可见", (_t.perf_counter() - self._perf_t0) * 1000.0))
        self._perf_t0 = None
        prev = 0.0
        parts = []
        for label, ms in marks:
            parts.append(f"{label}={ms:.0f}ms({ms - prev:+.0f})")
            prev = ms
        text = " → ".join(parts)
        tag = getattr(self, "_perf_tag", "")
        self._perf_last = (tag, prev, text)
        try:
            _LOG.info("设置页打开[%s] 总计 %.0fms | %s", tag, prev, text)
        except Exception:              # noqa: BLE001
            pass
        if getattr(self, "_pending_fill", False):
            self._pending_fill = False
            QTimer.singleShot(0, self._settings_fill_deferred)

    # ---- 设置页构造/预热 ----
    def _ensure_settings(self):
        """只建面板 + 连信号，不显示、不回填；预热和正式打开都走这里。"""
        if self._settings is not None:
            return self._settings
        from screen_settings import SettingsPanel

        panel = SettingsPanel(self)
        panel.saved.connect(self._save_settings)
        panel.cancelled.connect(self._close_settings)
        panel.master.connect(self.open_change_master)
        panel.io.connect(self.open_io)
        panel.trash.connect(self.open_trash)
        panel.audit.connect(self.open_audit)
        panel.backup.connect(self.open_backup)
        panel.lan.connect(self.open_sync)
        panel.support.connect(self.open_support)
        panel.recover.connect(self.open_recover)
        panel.quick.connect(self.open_quick)
        panel.files.connect(self.open_files)
        panel.mirror_pick.connect(self._pick_mirror_dir)
        panel.mirror_open.connect(self._open_mirror_dir)
        panel.qiaoshou_link.connect(self._link_qiaoshou)
        panel.qiaoshou_unlink.connect(self._unlink_qiaoshou)
        panel.agent_setup.connect(self._setup_agent)
        self._settings = panel
        return panel

    def prewarm_settings(self) -> None:
        """启动后在空闲时偷偷建好设置页（不显示），第一次点开就是热的。

        顺带把"联动/AI 状态"的探测先跑一遍存着——那一步要读注册表、
        还可能 spawn sc.exe，冷机器上几百毫秒，绝不能等用户点了才做。
        """
        try:
            self._ensure_settings()
        except Exception as _exc:      # noqa: BLE001
            _LOG.warning("设置页预热失败：%s", _exc)
            return
        try:
            # 底图（拉丝+暗角+斜面）也能先合成好，第一次点开 paint 只剩画字
            self._settings._bg_pix()
            # 再离屏画一遍：字形光栅化最贵的那一次留在预热里，别留给用户
            self._settings.grab()
        except Exception:              # noqa: BLE001
            pass
        self._settings_probe_start()

    def open_settings(self) -> None:
        _cold = self._settings is None
        self._perf_begin("冷启动" if _cold else "热启动")
        self._ensure_settings()
        self._perf_mark("构造")
        try:
            import i18n as _i18n_mod
            _mirror_on = bool(_i18n_mod.get_pref("mirrorEnabled", True))
        except Exception:
            _mirror_on = True
        try:
            self._settings.load(dict((self.vault.data or {}).get("settings") or {}),
                                autostart=self._autostart_on(),
                                recovery=bool(getattr(self.vault, "has_recovery", False)),
                                mirror_path=self._mirror_dir_text(),
                                mirror_on=_mirror_on)
        except Exception as _exc:      # noqa: BLE001  设置读不全也要能打开
            try:
                logging.getLogger("ui").warning("设置页回填失败：%s", _exc)
            except Exception:
                pass
            self._settings.load({}, autostart=False)
        self._perf_mark("回填偏好")

        # 首帧之前只做零成本的活：状态先用缓存/占位字，真探测在后台
        _cached = self._probe_cached()
        if _cached is not None:
            self._settings_probe_apply(_cached, silent=True)
            self._perf_mark("状态(缓存)")
        else:
            self._settings.set_link_state("探测中…")
            self._settings.set_agent_state("探测中…")

        self._settings.setGeometry(0, 0, WIN_W, WIN_H)
        self._settings._on_first_paint = self._perf_flush
        self._pending_fill = True
        self._settings.show()
        self._settings.raise_()
        self._settings.setFocus()
        self._perf_mark("已显示")
        if _cached is None:
            QTimer.singleShot(0, self._settings_probe_start)
        # 兜底：万一首帧迟迟没来（窗口被最小化、被遮挡），计数也不能一直空着
        QTimer.singleShot(250, self._settings_fill_fallback)

    def _settings_fill_fallback(self) -> None:
        if getattr(self, "_pending_fill", False):
            self._pending_fill = False
            self._settings_fill_deferred()

    # ---- 首帧之后才做的填数据 ----
    def _settings_fill_deferred(self) -> None:
        """回收站/自检/快照的计数要翻目录，放到首帧之后，别挡窗口出现。"""
        if self._settings is None:
            return
        import time as _t

        t = _t.perf_counter()
        try:
            self._settings.set_trash_count(len(self.vault.trash_items()))
            self._settings.set_audit_count(self._audit_count())
            self._settings.set_backup_count(self._backup_count())
            try:
                from pwm.vault import TRASH_DAYS

                self._settings.set_trash_policy(TRASH_DAYS)
            except Exception:
                pass
        except Exception:              # noqa: BLE001
            pass
        try:
            _LOG.info("设置页计数（首帧后）%.0fms",
                      (_t.perf_counter() - t) * 1000.0)
        except Exception:              # noqa: BLE001
            pass

    def _probe_cached(self):
        """45 秒内探过的状态直接用，免得每次点开都翻注册表。"""
        c = getattr(self, "_probe_cache", None)
        if not c:
            return None
        import time as _t

        if _t.time() - c[0] > 45.0:
            return None
        return c[1]

    def _settings_probe_start(self) -> None:
        """联动 / AI 客户端状态：读注册表 + 可能 spawn sc.exe，丢线程池。"""
        home = self._host_home()
        agent_home = self._agent_home_dir()
        env = dict(self.vault.env or {})
        sig = getattr(self, "_probe_sig", None)
        if sig is None:
            sig = _ProbeSignals(self)
            sig.done.connect(self._settings_probe_apply)
            self._probe_sig = sig

        def work():
            import time as _t

            t0 = _t.perf_counter()
            out: dict = {}
            try:
                from pwm import link as _lk

                st = _lk.state(home, env)
                out["link"] = (_lk.describe(st), _lk.describe_long(st))
            except Exception as _exc:      # noqa: BLE001
                out["link"] = ("状态读不出：" + type(_exc).__name__, "")
            try:
                from pwm import agentserve

                out["agent"] = agentserve.load_cfg(agent_home) if agent_home else {}
            except Exception:              # noqa: BLE001
                out["agent"] = {}
            out["ms"] = (_t.perf_counter() - t0) * 1000.0
            return out

        QThreadPool.globalInstance().start(_ProbeJob(work, sig))

    def _settings_probe_apply(self, out, silent: bool = False) -> None:
        if not out or self._settings is None:
            return
        import time as _t

        if not silent:
            self._probe_cache = (_t.time(), out)
        try:
            txt, tip = out.get("link") or ("", "")
            if txt:
                self._settings.set_link_state(txt)
                self._settings.set_link_tip(tip)
        except Exception:              # noqa: BLE001
            pass
        try:
            cfg = out.get("agent") or {}
            self._settings.set_agent_cfg(bool(cfg.get("enabled")),
                                         bool(cfg.get("allowPlain")))
            self._settings.set_agent_state(self._agent_state_text(cfg))
        except Exception:              # noqa: BLE001
            pass
        if not silent:
            try:
                _LOG.info("设置页状态探测（后台线程）%.0fms", out.get("ms", -1.0))
            except Exception:          # noqa: BLE001
                pass

    # ---- 锁定快捷键：Ctrl+Alt+P（任何程序里都管用） ----
    def apply_hotkey(self, on: bool) -> None:
        """设置里的「锁定快捷键」开关。填入热键恒定生效，所以探针不停。"""
        self._hotkey_on = bool(on)
        if not self._hotkey_timer.isActive():
            self._hotkey_timer.start()

    def _poll_hotkey(self) -> None:
        import time as _t

        try:
            from shell import fill_hotkey_down, hotkey_down
        except Exception:
            return

        now = _t.time()
        # 锁定：Ctrl+Alt+P（设置里可关）
        if self._hotkey_on and hotkey_down() and now - self._hotkey_at >= 1.5:
            self._hotkey_at = now
            if self._list is not None and self._list.isVisible():
                self.back_to_lock()
                if self._tray is not None:
                    self._tray.notify("已锁定", "Ctrl+Alt+P，主密码回来")

        # 一键填入：Ctrl+Shift+V，任何窗口里都管用
        if (fill_hotkey_down() and now - self._fill_at >= 1.2
                and not self._fill_busy):
            self._fill_at = now
            eid = ""
            if self._list is not None:
                try:
                    eid = self._list._entry_id(self._list._sel_key)
                except Exception:
                    eid = ""
            if eid:
                self._fill_entry(eid)

    # ---- 一键填入：把账号/密码"敲"进当前前台窗口 ----
    def _fill_entry(self, entry_id: str) -> None:
        """先把自己藏起来，把焦点还给上一个窗口，再按键。

        只在用户明确按了这个键 / 点了这个按钮时发生一次，
        不常驻键盘钩子、不读别的进程，杀软和商店都不会当注入看待。
        """
        if self.vault is None or not self.vault.unlocked:
            if self._list is not None:
                self._list.toast("先解锁再填入")
            return
        ent = self.vault.get(entry_id)
        if not ent:
            if self._list is not None:
                self._list.toast("这条已经不在了")
            return
        which = self._pick_identity(ent)
        if which is None:
            return
        account = str(which.get("value") or "")
        import logins as _lg
        password = _lg.password_for(ent, which)
        if not account and not password:
            if self._list is not None:
                self._list.toast("这条没记账号密码")
            return
        if self._fill_busy:
            return
        self._fill_busy = True

        import direct_fill

        was_visible = self.isVisible()

        def _go() -> None:
            try:
                direct_fill.fill(account, password)
                self.vault.audit("fill", ent.get("title", ""), "ok")
            except Exception as exc:      # noqa: BLE001
                if self._list is not None:
                    self._list.toast(f"填入失败：{exc}")
            if was_visible:
                QTimer.singleShot(260, _back)
            else:
                self._fill_busy = False

        def _back() -> None:
            self._fill_busy = False
            self.show()
            self.raise_()
            self.activateWindow()
            if self._list is not None:
                self._list.toast("已填入当前光标处")

        if was_visible:
            self.hide()
            QTimer.singleShot(320, _go)     # 给系统时间把焦点还回去
        else:
            _go()

    # ---- 显形：只在屏上亮几秒，不碰剪贴板 ----
    def _reveal_entry(self, entry_id: str) -> None:
        if self.vault is None or not self.vault.unlocked:
            return
        ent = self.vault.get(entry_id)
        if not ent:
            if self._list is not None:
                self._list.toast("这条已经不在了")
            return
        secs = int((self.vault.data.get("settings") or {}).get("revealSeconds") or 8)
        if self._list is not None:
            # 再点一下就是收起来（不是把 30 秒重新计时）——人说停就停
            if self._list.is_revealed(entry_id):
                self._list.hide_revealed()
                self.vault.audit("reveal", ent.get("title", ""), "off")
                return
            self._list.show_revealed(entry_id, str(ent.get("password") or ""), secs)
            self.vault.audit("reveal", ent.get("title", ""), "ok")

    # ---- s8：证件详情卡「复制某字段」 ----
    def _doc_field_value(self, entry_id: str, field_key: str):
        """取条目 doc 里的字段值 + 字段元数据；取不到返回 (None, None, None)。"""
        if self.vault is None or not self.vault.unlocked:
            return (None, None, None)
        try:
            ent = self.vault.get(entry_id)
        except Exception:
            ent = None
        if not ent:
            return (None, None, None)
        doc = ent.get("doc") or {}
        val = str(doc.get(field_key) or "").strip()
        spec = None
        try:
            import doc_types
            tid = str(ent.get("template") or "")
            for f in doc_types.fields(tid) or []:
                if isinstance(f, dict) and f.get("key") == field_key:
                    spec = f
                    break
        except Exception:
            spec = None
        return (ent, val, spec)

    def _copy_doc_field(self, entry_id: str, field_key: str) -> None:
        ent, val, spec = self._doc_field_value(entry_id, field_key)
        if ent is None:
            if self._list is not None:
                self._list.toast("这条已经不在了")
            return
        if not val:
            if self._list is not None:
                self._list.toast("这一栏是空的")
            return
        # 号码类属于敏感值：要先过二次确认（与银行卡卡号同一套 5 分钟免重输）
        sensitive = bool((spec or {}).get("secret"))
        if not sensitive:
            try:
                import doc_types
                sensitive = (field_key == doc_types.number_field(str(ent.get("template") or "")))
            except Exception:
                pass
        import time as _t
        if sensitive and _t.time() >= self._auth_until:
            if self._lock is not None:
                self._lock._toggle_mode("master")
                self._lock._door.clear()
                self._lock.show()
                self._lock.raise_()
                self._lock.setFocus()
            if self._list is not None:
                self._list.toast("复制证件号前请核对主密码")
            return
        QApplication.clipboard().setText(val)
        self._clip = val
        secs = self._clip_seconds()
        QTimer.singleShot(secs * 1000, self._clear_clip)
        try:
            self.vault.mark_used(entry_id)
            self.vault.audit("copy", ent.get("title", ""), f"doc:{field_key}")
            self.vault.save()
        except Exception:
            pass
        if self._list is not None:
            self._list.toast(f"已复制（{secs} 秒后清剪贴板）")

    # ---- s8：条目照片全屏查看 / 单张删除 ----
    def _open_entry_photo(self, entry_id: str, index: int = 0) -> None:
        if self.vault is None or not self.vault.unlocked:
            return
        try:
            ent = self.vault.get(entry_id)
        except Exception:
            ent = None
        photos = list((ent or {}).get("photos") or [])
        if not photos:
            if self._list is not None:
                self._list.toast("这条没有照片")
            return
        try:
            from photo_widgets import PhotoViewer
        except Exception:
            return
        if self._photo_viewer is None:
            self._photo_viewer = PhotoViewer(self)
            self._photo_viewer.closed.connect(self._close_photo_viewer)
            self._photo_viewer.deleted.connect(self._delete_entry_photo)
        self._photo_ctx = entry_id
        self._photo_viewer.show_photo(photos, max(0, min(int(index), len(photos) - 1)))
        self._photo_viewer.setGeometry(0, 0, WIN_W, WIN_H)
        self._photo_viewer.show()
        self._photo_viewer.raise_()
        self._photo_viewer.setFocus()

    def _close_photo_viewer(self) -> None:
        if self._photo_viewer is not None:
            self._photo_viewer.hide()
        self._photo_ctx = None
        if self._list is not None:
            self._list.setFocus()

    def _delete_entry_photo(self, index: int) -> None:
        eid = self._photo_ctx
        if not eid or self.vault is None:
            return
        try:
            import photos as photos_mod
            ent = self.vault.get(eid)
            if not photos_mod.remove_photo(ent, int(index)):
                return
            self.vault.save()
            self.vault.audit("photo", ent.get("title", ""), "ok", "",
                             f"delete #{int(index)}")
            if self._list is not None:
                self._list.set_entries(self.vault.entries())
                self._list.toast("照片已删除")
        except Exception as exc:      # noqa: BLE001
            if self._list is not None:
                self._list.toast(f"删除失败：{exc}")

    # ---- s8：证件详情卡「重新识别」→ 打开编辑页并直接起识别 ----
    def _ocr_again(self, entry_id: str) -> None:
        if self.vault is None or not self.vault.unlocked:
            return
        self.open_edit_entry(entry_id)
        if self._edit is not None:
            QTimer.singleShot(120, lambda: self._edit and self._edit._open_ocr(True))

    # ---- 银行卡：二次确认（主密码 / 5 分钟免重输）后才放明文 ----
    def _auth_ok(self, pwd: str) -> bool:
        """先看免重输窗口是否仍有效；过期再用主密码核对。通过就续窗口。"""
        import time as _t

        if self.vault is None:
            return False
        if _t.time() < self._auth_until:
            return True
        try:
            if self.vault.verify_master(pwd):
                self._auth_until = _t.time() + 300   # 5 分钟免重输
                return True
        except Exception:
            pass
        return False

    # ---- 库被外部改过：认出磁盘那份，认不出就提醒别覆盖 ----
    def _check_external(self) -> None:
        if self.vault is None or not self.vault.unlocked or self._list is None:
            return
        try:
            if not self.vault.external_change():
                return
            if self.vault.reload_disk():
                self._list.set_entries(self.vault.entries())
                self._refresh_meta()
                self._list.toast("库在外面被改过，已重新载入")
                self.vault.audit("reload", "disk", "ok")
            else:
                keep = self.vault.park_conflict()
                self._list.toast("磁盘上的库换了主密码或被覆盖，磁盘那份已另存副本")
                self.vault.audit("conflict", keep or "", "park")
        except Exception:
            pass

    # ---- S1：密码历史 ----
    def open_history(self, entry_id: str) -> None:
        if self._history is None:
            from screen_history import HistoryPanel

            self._history = HistoryPanel(self.vault, self)
            self._history.closed.connect(self._close_history)
            self._history.copy_password.connect(self._copy_history_pwd)
        self._history.set_vault(self.vault)
        self._history.setGeometry(0, 0, WIN_W, WIN_H)
        self._history.open_for(entry_id)
        self._history.show()
        self._history.raise_()
        self._history.setFocus()

    def _close_history(self) -> None:
        if self._history is not None:
            self._history.hide()
        if self._list is not None:
            self._list.setFocus()

    def _copy_history_pwd(self, pwd: str, title: str) -> None:
        """旧密码也走同一条复制通道：限时清剪贴板 + 记审计。"""
        if not pwd:
            return
        QApplication.clipboard().setText(pwd)
        self._clip = pwd
        secs = self._clip_seconds()
        QTimer.singleShot(secs * 1000, self._clear_clip)
        try:
            self.vault.audit("copy", title, "history")
            self.vault.save()
        except Exception:
            pass

    # ---- S1：安全检查 ----
    def open_audit(self) -> None:
        if self._audit is None:
            from screen_audit import SecurityPanel

            self._audit = SecurityPanel(self.vault, self)
            self._audit.closed.connect(self._close_audit)
            self._audit.pick.connect(self._audit_pick)
        self._audit.set_vault(self.vault)
        self._audit.setGeometry(0, 0, WIN_W, WIN_H)
        self._audit.show()
        self._audit.raise_()
        self._audit.setFocus()

    def _close_audit(self) -> None:
        if self._audit is not None:
            self._audit.hide()
        if self._list is not None:
            self._list.setFocus()

    def _audit_pick(self, entry_id: str) -> None:
        """在安全检查里点了一条：收起面板，回列表把那条选中。"""
        self._close_audit()
        if self._settings is not None:
            self._settings.hide()
        if self._list is not None:
            ok = self._list.select_entry(entry_id)
            if not ok:
                self._list.toast("这条已经不在了")

    def _audit_count(self) -> int:
        try:
            from screen_audit import audit_entries

            return len(audit_entries(self.vault.entries()))
        except Exception:
            return 0

    # ---- S2：备份与恢复 ----
    def _backup_count(self) -> int:
        try:
            return len(self.vault.snapshots())
        except Exception:
            return 0

    def open_backup(self) -> None:
        if self._backup is None:
            from screen_backup import BackupPanel

            self._backup = BackupPanel(self.vault, self)
            self._backup.closed.connect(self._close_backup)
            self._backup.restored.connect(self._backup_restored)
        self._backup.set_vault(self.vault)
        self._backup.setGeometry(0, 0, WIN_W, WIN_H)
        self._backup.show()
        self._backup.raise_()
        self._backup.setFocus()

    def _close_backup(self) -> None:
        if self._backup is not None:
            self._backup.hide()
        if self._settings is not None and self._settings.isVisible():
            self._settings.set_backup_count(self._backup_count())
            self._settings.setFocus()
        elif self._list is not None:
            self._list.setFocus()

    def _backup_restored(self, stats: dict) -> None:
        """恢复了一份备份：库内容整个换了，列表和锁屏读数都得重来。"""
        if self._list is not None:
            self._list.set_entries(self.vault.entries())
            self._list.toast(str(stats.get("msg") or "已恢复"))
        self._refresh_meta()
        if self._settings is not None and self._settings.isVisible():
            self._settings.set_backup_count(self._backup_count())
            self._settings.set_trash_count(len(self.vault.trash_items()))
            self._settings.set_audit_count(self._audit_count())

    def open_sync(self) -> None:
        panel = self._ensure_sync_panel()
        panel.setGeometry(0, 0, WIN_W, WIN_H)
        panel.show()
        panel.raise_()
        panel.setFocus()

    def _ensure_sync_panel(self):
        if self._sync is None:
            from screen_sync import SyncPanel

            self._sync = SyncPanel(self.vault, self)
            self._sync.closed.connect(self._close_sync)
            self._sync.changed.connect(self._sync_changed)
            self._sync.attempted.connect(self._sync_attempted)
        return self._sync

    # ---------------------------------------------------------------- 支持作者
    def open_support(self) -> None:
        if self._support is None:
            from screen_support import SupportPanel

            self._support = SupportPanel(self)
            self._support.closed.connect(self._close_support)
        self._support.refresh()
        self._support.setGeometry(0, 0, WIN_W, WIN_H)
        self._support.show()
        self._support.raise_()
        self._support.setFocus()

    def _close_support(self) -> None:
        if self._support is not None:
            self._support.hide()
        if self._settings is not None and self._settings.isVisible():
            self._settings.setFocus()

    # ---- 库身份（库名与配色） ----
    # ---- 赞助者徽章（BackerLink：和巧手共用 %LOCALAPPDATA%\BackerLink\state.json） ----
    def _apply_backer(self) -> None:
        """启动/刷新时读一次共享状态；读不到或验不过就当没有，不报错。"""
        tier = ""
        try:
            import backer_link
            st = backer_link.read_state()
            if st.get("on"):
                tier = str(st.get("tier") or "")
        except Exception:
            tier = ""
        try:
            self._list.set_backer(tier)
        except Exception:
            pass

    def open_backer(self) -> None:
        """点徽章位：已点亮就报档位并问要不要换码，未点亮就收感谢码。"""
        try:
            import backer_link
        except Exception:
            return
        cur = backer_link.read_state()
        head = ("当前档位：%s（%s）" % (backer_link.title_of(cur["tier"]),
                                   backer_link.badge_of(cur["tier"]))) if cur.get("on") \
            else "这台机器上还没有赞助者徽章"
        box = QInputDialog(self)
        box.setWindowTitle("赞助者徽章")
        box.setLabelText(head + "\n\n把感谢码粘进来（留空则不动）：")
        box.setInputMode(QInputDialog.InputMode.TextInput)
        box.resize(560, 260)
        if box.exec() != QInputDialog.DialogCode.Accepted:
            return
        code = (box.textValue() or "").strip()
        if not code:
            return
        res = backer_link.accept_code(code)
        if not res.get("ok"):
            self._list.set_backer(cur.get("tier") if cur.get("on") else "")
            QMessageBox.information(self, "赞助者徽章",
                                    "这枚码没通过：%s" % (res.get("code") or "未知原因"))
            return
        self._apply_backer()
        if res.get("kept"):
            QMessageBox.information(self, "赞助者徽章",
                                    "已是最高的「%s」，这枚低一档，保留原档位。"
                                    % backer_link.title_of(res["kept"]))
        else:
            QMessageBox.information(self, "赞助者徽章",
                                    "点亮了：%s（%s）"
                                    % (backer_link.title_of(res["tier"]),
                                       backer_link.badge_of(res["tier"])))

    def open_profile(self) -> None:
        if self.vault is None:
            return
        if self._profile is None:
            from screen_profile import ProfilePanel

            self._profile = ProfilePanel(self)
            self._profile.saved.connect(self._save_profile)
            self._profile.cancelled.connect(self._close_profile)
        self._profile.set_profile(
            str(getattr(self.vault, "display_name", "") or ""),
            str(getattr(self.vault, "display_color", "green") or "green"))
        self._profile.setGeometry(0, 0, WIN_W, WIN_H)
        self._profile.show()
        self._profile.raise_()
        self._profile.setFocus()

    def _save_profile(self, name: str, color: str) -> None:
        if self.vault is None:
            return
        try:
            self.vault.set_profile(name, color)
        except Exception as exc:
            try:
                self._lock.show_error(f"库名保存失败：{exc}")
            except Exception:
                pass
            return
        if self._list is not None:
            self._list.set_vault_profile(name, color)
        self._close_profile()

    def _close_profile(self) -> None:
        if self._profile is not None:
            self._profile.hide()
        if self._list is not None:
            self._list.setFocus()

    # ---- 救援码与密码提示 ----
    def open_recover(self) -> None:
        if self._recover is None:
            from screen_recover import RecoverPanel

            self._recover = RecoverPanel(self)
            self._recover.hint_saved.connect(self._save_hint)
            self._recover.recovery_changed.connect(self._recovery_changed)
            self._recover.cancelled.connect(self._close_recover)
        self._recover.set_vault(self.vault)
        self._recover.setGeometry(0, 0, WIN_W, WIN_H)
        self._recover.show()
        self._recover.raise_()
        self._recover.setFocus()

    def _save_hint(self, text: str) -> None:
        # 双保险：面板里已经拦过一次，这儿再拦一次（别处调用也不会写进去）
        if text:
            for cand in (text.strip(), text.strip().replace(" ", "")):
                try:
                    if cand and self.vault is not None and self.vault.verify_master(cand):
                        return
                except Exception:
                    pass
        try:
            import i18n

            i18n.set_pref("hint", text[:80])
        except Exception:
            pass
        try:
            self.vault.audit("hint", "vault", "set" if text else "clear")
        except Exception:
            pass
        self._apply_lock_prefs()

    def _recovery_changed(self) -> None:
        """生成/关闭救援码后：锁屏入口、设置页状态都要跟着变。"""
        try:
            self.vault.audit("recovery", "vault",
                             "on" if self.vault.has_recovery else "off")
        except Exception:
            pass
        self._apply_lock_prefs()

    def _close_recover(self) -> None:
        if self._recover is not None:
            self._recover.hide()
        self._apply_lock_prefs()
        if self._settings is not None and self._settings.isVisible():
            try:
                self._settings.load(dict((self.vault.data or {}).get("settings") or {}),
                                    autostart=self._autostart_on(),
                                    recovery=bool(getattr(self.vault, "has_recovery", False)))
            except Exception:
                pass
            self._settings.setFocus()

    # ---------------------------------------------------------------- 自动同步
    def _ensure_target_index(self, panel, tgt: dict) -> int:
        """上次那台不在列表里就补到最前，返回它在列表里的下标。"""
        idx = next((i for i, d in enumerate(panel._devices) if d["ip"] == tgt["ip"]), -1)
        if idx < 0:
            panel._devices.insert(0, tgt)
            idx = 0
        return idx

    def _lan_tick(self) -> None:
        """库文件变了一下，稳 8 秒后自己推给上次那台。"""
        import time as _t

        if self.vault is None or not self.vault.unlocked:
            self._lan_dirty_at = 0.0
            return
        cfg = ((self.vault.data or {}).get("settings") or {}).get("lanSync") or {}
        if not cfg.get("auto"):
            return
        now = _t.monotonic()
        try:
            m = os.path.getmtime(self.vault.path)
        except OSError:
            return
        if m != self._lan_mtime:
            self._lan_mtime = m
            self._lan_dirty_at = now
            return
        if not self._lan_dirty_at or now - self._lan_dirty_at < LAN_DEBOUNCE_SECONDS:
            return
        if now < self._lan_fail_until:
            return
        panel = self._ensure_sync_panel()
        tgt = panel.last_target()
        if tgt is None:
            return
        idx = self._ensure_target_index(panel, tgt)
        if panel._busy:
            return
        self._lan_dirty_at = 0.0
        self._lan_auto_running = True
        self._lan_auto_quiet = True
        panel.sync_with(idx)

    def _sync_attempted(self, result: dict) -> None:
        import time as _t

        auto = self._lan_auto_running
        from_tray = self._lan_from_tray
        self._lan_auto_running = False
        self._lan_from_tray = False
        if result.get("ok"):
            self._lan_fail_until = 0.0
            self._lan_warned = False
            if from_tray and self._tray is not None:
                try:
                    from lan_sync import merge_report

                    self._tray.notify("已同步", merge_report(result.get("stats") or {}))
                except Exception:
                    pass
            return
        self._lan_auto_quiet = False
        if not auto and not from_tray:
            return
        self._lan_fail_until = _t.monotonic() + LAN_BACKOFF_SECONDS      # 5 分钟后再试
        if not self._lan_warned and self._tray is not None:
            self._lan_warned = True
            try:
                self._tray.notify("没连上另一台", str(result.get("err") or "等它上线再自动推"))
            except Exception:
                pass

    def sync_now_from_tray(self) -> None:
        """托盘点「同步一次」：跟上次那台对一次，不出面板。"""
        if self.vault is None or not self.vault.unlocked:
            self.show_from_tray()
            return
        panel = self._ensure_sync_panel()
        tgt = panel.last_target()
        if tgt is None:
            if self._tray is not None:
                self._tray.notify("还没配过对", "设置 → 局域网同步，先跟一台对上")
            return
        if panel._busy:
            if self._tray is not None:
                self._tray.notify("正在同步", "上一次还没结束")
            return
        idx = self._ensure_target_index(panel, tgt)
        self._lan_from_tray = True
        self._lan_auto_quiet = True
        panel.sync_with(idx)

    def _close_sync(self) -> None:
        if self._sync is not None:
            self._sync.hide()
        self._update_lan_state()
        if self._settings is not None and self._settings.isVisible():
            self._settings.setFocus()
        elif self._list is not None:
            self._list.setFocus()

    def _sync_changed(self, stats: dict) -> None:
        """同步把库改了：列表重画，顺手说一句改了多少（自动同步时不吵）。

        这里顺手把 mtime 记成"干净"：同步自己刚写完盘，若不当成干净，
        8 秒后 _lan_tick 又会把这次写盘当成本机新改动推出去，两台机就互相
        推个没完（实测 ~18 秒一轮，每次两遍全库重写）。
        """
        try:
            self._lan_mtime = os.path.getmtime(self.vault.path)
        except OSError:
            pass
        self._lan_dirty_at = 0.0
        loud = not self._lan_auto_quiet
        self._lan_auto_quiet = False
        if self._list is not None:
            self._list.set_entries(self.vault.entries())
            if loud:
                self._list.toast(str(stats.get("msg") or "同步完成"))
        self._refresh_meta()
        if self._settings is not None and self._settings.isVisible():
            self._settings.set_trash_count(len(self.vault.trash_items()))
            self._settings.set_audit_count(self._audit_count())
            self._settings.set_backup_count(self._backup_count())

    def _update_lan_state(self) -> None:
        """设置面板那行小字：现在是在接收，还是只等着手动推。"""
        if self._settings is None:
            return
        if self._sync is not None and self._sync.server_running():
            self._settings.set_lan_state(f"正在接收 · {self._sync.addr()}")
        else:
            self._settings.set_lan_state("")

    def _purge_trash_if_due(self) -> None:
        """解锁后清一次回收站里放太久的。清掉了就报一声，别闷着删。"""
        try:
            from pwm.vault import TRASH_DAYS

            gone = self.vault.purge_trash(TRASH_DAYS)
        except Exception:
            return
        if gone and self._list is not None:
            self._list.toast(f"回收站里超过 {TRASH_DAYS} 天的 {gone} 条已自动清掉")

    def _self_check(self) -> None:
        """解锁后扫一遍库结构：坏的别闷着，直接把话说出来。"""
        if self.vault is None or not self.vault.unlocked:
            return
        try:
            from integrity import check, headline

            result = check(self.vault.data or {})
        except Exception:
            return
        self._health = result
        line = headline(result)
        if line and self._list is not None:
            self._list.toast(line)
        if not result.get("ok"):
            # 有硬错误就留个审计脚印，事后能查到是哪次解锁发现的
            try:
                self.vault.audit("self_check", "structure", "error",
                                 detail=line[:120])
            except Exception:
                pass

    # ---- S1：回收站 ----
    def open_trash(self) -> None:
        if self._trash is None:
            from screen_trash import TrashPanel

            self._trash = TrashPanel(self.vault, self)
            self._trash.closed.connect(self._close_trash)
            self._trash.restored.connect(self._trash_restored)
            self._trash.purged.connect(self._trash_purged)
        self._trash.set_vault(self.vault)
        self._trash.setGeometry(0, 0, WIN_W, WIN_H)
        self._trash.show()
        self._trash.raise_()
        self._trash.setFocus()

    def _close_trash(self) -> None:
        if self._trash is not None:
            self._trash.hide()
        if self._settings is not None and self._settings.isVisible():
            self._settings.set_trash_count(len(self.vault.trash_items()))
            self._settings.setFocus()
        elif self._list is not None:
            self._list.setFocus()

    def _trash_restored(self, _entry_id: str) -> None:
        if self._list is not None:
            self._list.set_entries(self.vault.entries())
        self._refresh_meta()

    def _trash_purged(self) -> None:
        self._refresh_meta()

    def _close_settings(self) -> None:
        if self._settings is not None:
            self._settings.hide()
        if self._list is not None:
            self._list.setFocus()

    def _save_settings(self, values: dict) -> None:
        # 语言单独处理：它不进加密库，写在 ui.json 里，锁屏也要用
        lang_changed = False
        if "language" in values:
            try:
                import i18n

                want = "en" if str(values.get("language") or "").lower().startswith("en") else "zh"
                if want != i18n.get_lang():
                    i18n.set_lang(want)
                    lang_changed = True
            except Exception:
                lang_changed = False
        if "hotkey" in values:
            self.apply_hotkey(values["hotkey"] is True)
        # 证件集 / 照片缩略图 / 保留原图 / 巧手镜像：这些是"界面偏好"，
        # 存在 ui.json（锁屏与设置页都要读，且不进加密库免得跟着备份漂）
        try:
            import i18n as _i18n

            if "idSet" in values:
                _i18n.set_pref("idSet", str(values.get("idSet") or "auto"))
            if "listThumbs" in values:
                _i18n.set_pref("listThumbs", bool(values.get("listThumbs")))
            if "keepPhotoOriginal" in values:
                _i18n.set_pref("photoKeepOriginal", bool(values.get("keepPhotoOriginal")))
            if "mirrorEnabled" in values:
                _i18n.set_pref("mirrorEnabled", bool(values.get("mirrorEnabled")))
        except Exception:
            pass
        if "hostUnlock" in values:      # 设置页目前没有这一行，留着给托盘菜单/以后用
            okv, msgv = self._set_host_unlock(bool(values.get("hostUnlock")))
            if self._list is not None:
                self._list.toast(("托管解锁：" if okv else "托管解锁没成：") + msgv)
        try:
            s = (self.vault.data or {}).setdefault("settings", {})
            s["autolockMinutes"] = int(values.get("autolockMinutes") or 5)
            s["clipboardSeconds"] = int(values.get("clipboardSeconds") or 30)
            s["genLength"] = int(values.get("genLength") or s.get("genLength") or 20)
            # 开关不写进库，重启就丢（曾经真丢过）；没传就保持原样
            if "hotkey" in values:
                s["hotkey"] = bool(values.get("hotkey"))
            self.vault.save()
            self.vault.audit("settings", "update", "ok")
        except Exception as exc:
            if self._list is not None:
                self._list.toast(f"保存失败：{exc}")
            return
        want = bool(values.get("autostart"))
        try:
            self._set_autostart(want)
            tail = "开机自启已开" if want else "开机自启已关"
        except Exception as exc:
            tail = f"自启没改成：{exc}"
        # 「给 AI 用」两个开关落在 agent.json，不进加密库
        if "agentEnabled" in values or "agentAllowPlain" in values:
            try:
                from pwm import agentserve

                home = self._agent_home_dir()
                if home:
                    acfg = agentserve.load_cfg(home)
                    if "agentEnabled" in values:
                        on = bool(values.get("agentEnabled"))
                        acfg["enabled"] = on
                        if on:
                            if not acfg.get("token"):
                                acfg["token"] = agentserve.new_token()
                            srv = getattr(self, "_agent_srv", None)
                            if srv is not None and getattr(srv, "port", None):
                                acfg["port"] = srv.port
                    if "agentAllowPlain" in values:
                        acfg["allowPlain"] = bool(values.get("agentAllowPlain"))
                    agentserve.save_cfg(home, acfg)
                    on = bool(acfg.get("enabled"))
                    tail = f"{tail} · AI 调用{'已开' if on else '已关'}"
            except Exception:
                pass
        self._close_settings()
        self._refresh_meta()
        if lang_changed:
            self._repaint_all()
        # 列表屏读的是 ui.json 里的偏好（缩略图 / 证件集跟着语言走），保存后让它重读一次
        try:
            if self._list is not None and hasattr(self._list, "reload_prefs"):
                self._list.reload_prefs()
        except Exception:
            pass
        if self._list is not None:
            if "mirrorEnabled" in values and not values.get("mirrorEnabled"):
                tail = f"{tail} · 巧手镜像已关"
            elif "mirrorEnabled" in values:
                tail = f"{tail} · 巧手镜像→{self._mirror_dir_text()}"
            self._list.toast(f"设置已保存 · {tail}")

    # ---- 无人值守解锁（托管解锁）：给巧手半夜用 ----
    def _host_home(self) -> str:
        import os as _os

        try:
            return _os.path.dirname(self.vault.path)
        except Exception:
            return ""

    def _host_unlock_on(self) -> bool:
        try:
            from pwm import host_unlock as _hu

            return bool(_hu.status(self._host_home(), self.vault.env or {}).get("present"))
        except Exception:
            return False

    def _host_cfg_set(self, home: str, enabled: bool) -> None:
        """同步服务端开关：pwm serve 启动时靠 config.json 决定要不要自动开库。"""
        import json as _json
        import os as _os

        path = _os.path.join(home, "config.json")
        cfg = {}
        try:
            if _os.path.exists(path):
                with open(path, "r", encoding="utf-8") as fh:
                    cfg = _json.load(fh) or {}
        except Exception:
            cfg = {}
        cfg.setdefault("hostUnlock", {})["enabled"] = bool(enabled)
        cfg["hostUnlock"].setdefault("keepUnlocked", True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            _json.dump(cfg, fh, ensure_ascii=False, indent=2)
        _os.replace(tmp, path)

    def _set_host_unlock(self, want: bool) -> tuple[bool, str]:
        """开/关托管解锁。开了就等于把库钥匙交给本机本账户保管。"""
        from pwm import host_unlock as _hu

        home = self._host_home()
        if not home:
            return False, "找不到库目录"
        if not want:
            _hu.revoke(home)
            self._host_cfg_set(home, False)
            self.vault.audit("host-unlock", "revoke", "ok")
            return True, "已撤销托管封包，巧手需要你重新解锁"
        if not self.vault.unlocked:
            return False, "库得先解锁"
        _hu.seal(home, self.vault.env or {}, self.vault.key or b"")
        self._host_cfg_set(home, True)
        self.vault.audit("host-unlock", "seal", "ok")
        return True, "已封好托管钥匙，巧手可无人值守解锁"

    # ---- 一键联动巧手：找它 → 交钥匙 → 本地封包 → 开开关 ----
    def _refresh_link_state(self) -> None:
        if self._settings is None:
            return
        try:
            from pwm import link as _lk

            st = _lk.state(self._host_home(), self.vault.env or {})
            self._settings.set_link_state(_lk.describe(st))
            self._settings.set_link_tip(_lk.describe_long(st))
        except Exception as _exc:      # noqa: BLE001
            self._settings.set_link_state("状态读不出：" + type(_exc).__name__)

    def _link_qiaoshou(self) -> None:
        """一个按钮做完：不用填路径，也不用自己找巧手装哪儿。

        真活儿放到事件循环下一拍做：enroll 要等巧手服务轮询（1 秒级），
        在鼠标按下事件里干等会把窗口卡住、还会把后续点击吃掉。
        """
        if self._link_running:
            return
        self._link_running = True
        if self._settings is not None:
            self._settings.set_link_busy(True)
        try:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(60, self._link_qiaoshou_run)
        except Exception:
            self._link_qiaoshou_run()

    def _link_qiaoshou_run(self) -> None:
        home = self._host_home()
        try:
            if not home:
                if self._list is not None:
                    self._list.toast("找不到库目录")
                return
            if not self.vault.unlocked:
                if self._list is not None:
                    self._list.toast("先把库解锁，再点一键联动")
                return
            from pwm import link as _lk

            res = _lk.link(home, self.vault.env or {}, self.vault.key or b"")
            try:
                self.vault.audit("qiaoshou-link",
                                 "link" if res.get("ok") else "fail", "ok")
            except Exception:
                pass
            if self._list is not None:
                self._list.toast(("联动成功 · " if res.get("ok") else "联动没成：")
                                 + str(res.get("msg") or ""))
        except Exception as _exc:      # noqa: BLE001
            if self._list is not None:
                self._list.toast("联动异常：" + type(_exc).__name__)
        finally:
            self._link_running = False
            if self._settings is not None:
                self._settings.set_link_busy(False)
            self._refresh_link_state()

    def _unlink_qiaoshou(self) -> None:
        from pwm import link as _lk

        try:
            res = _lk.unlink(self._host_home(), self.vault.env or {})
        except Exception as _exc:      # noqa: BLE001
            res = {"ok": False, "msg": type(_exc).__name__}
        self._refresh_link_state()
        if self._list is not None:
            self._list.toast(str(res.get("msg") or "已解除"))

    # ---- 给 AI / Agent 用：一键接入 ----
    def _agent_home_dir(self) -> str:
        home = getattr(self, "_agent_home", "")
        if home:
            return home
        try:
            return os.path.dirname(self.vault.path)
        except Exception:
            return ""

    def _refresh_agent_state(self) -> None:
        if self._settings is None:
            return
        home = self._agent_home_dir()
        if not home:
            return
        try:
            from pwm import agentserve

            cfg = agentserve.load_cfg(home)
        except Exception:
            return
        self._settings.set_agent_cfg(bool(cfg.get("enabled")),
                                     bool(cfg.get("allowPlain")))
        self._settings.set_agent_state(self._agent_state_text(cfg))

    @staticmethod
    def _agent_state_text(cfg: dict) -> str:
        if not cfg.get("enabled"):
            return "没开 · AI 调不进来"
        names = [n for n, row in (cfg.get("clients") or {}).items()
                 if isinstance(row, dict) and row.get("trusted")]
        if not names:
            return "已开 · 还没接入客户端"
        shown = "、".join(names[:2])
        if len(names) > 2:
            shown = f"{shown} 等 {len(names)} 个"
        return f"已开 · {shown}"

    def _setup_agent(self) -> None:
        """按钮按下时只置忙，真活儿放到事件循环之后（别在 press 里阻塞）。"""
        if self._settings is None:
            return
        self._settings.set_agent_state("正在接入…", True)
        QTimer.singleShot(60, self._setup_agent_run)

    def _setup_agent_run(self) -> None:
        if self._settings is None:
            return
        home = self._agent_home_dir()
        if not home:
            self._settings.set_agent_state("找不到库目录", False)
            return
        try:
            from pwm import agentserve

            cfg = agentserve.load_cfg(home)
            # 点这颗按钮就是要用，顺手把总闸打开（明文仍看它自己的开关）
            cfg["enabled"] = True
            if not cfg.get("token"):
                cfg["token"] = agentserve.new_token()
            srv = getattr(self, "_agent_srv", None)
            if srv is not None and getattr(srv, "port", None):
                cfg["port"] = srv.port
            agentserve.save_cfg(home, cfg)
        except Exception as exc:                       # noqa: BLE001
            self._settings.set_agent_state(f"写配置失败：{exc}", False)
            return
        try:
            import agent_setup

            res = agent_setup.setup(home)
        except Exception as exc:                       # noqa: BLE001
            self._settings.set_agent_state(f"接入失败：{type(exc).__name__}", False)
            return
        written = res.get("written") or []
        if written:
            text = "已接入 " + "、".join(written)
        else:
            text = "没找到已装的客户端 · 说明已放库目录"
        cfg = {}
        try:
            from pwm import agentserve

            cfg = agentserve.load_cfg(home)
            self._settings.set_agent_cfg(bool(cfg.get("enabled")),
                                         bool(cfg.get("allowPlain")))
        except Exception:
            pass
        self._settings.set_agent_state(text, False)
        if self._list is not None:
            self._list.toast(text + "（设置 → 给 AI 用）")

    # ---- 巧手镜像目录：设置页里能看、能改、能打开 ----
    def _mirror_dir_text(self) -> str:
        try:
            import backup_mirror

            return backup_mirror.resolve_dir()
        except Exception:
            return ""

    def _pick_mirror_dir(self) -> None:
        """设置页「选目录」：选完立刻写偏pref，主库下次保存就落到新目录。"""
        from PySide6.QtWidgets import QFileDialog

        cur = self._mirror_dir_text()
        try:
            chosen = QFileDialog.getExistingDirectory(self, "选一个给巧手读的镜像目录", cur)
        except Exception:
            chosen = ""
        if not chosen:
            return
        try:
            import i18n

            i18n.set_pref("mirrorDir", chosen)
        except Exception:
            pass
        if self._settings is not None:
            self._settings.set_mirror_path(chosen)
        if self._list is not None:
            self._list.toast("镜像目录已改，下次保存生效")

    def _open_mirror_dir(self) -> None:
        path = self._mirror_dir_text()
        try:
            os.makedirs(path, exist_ok=True)
            os.startfile(path)      # noqa: S606  (Windows 打开资源管理器)
        except Exception as exc:
            if self._list is not None:
                self._list.toast(f"打不开目录：{exc}")

    # ---- 文件加密屏 ----
    def open_files(self) -> None:
        if self._files is None:
            from screen_files import FileCryptoPanel

            self._files = FileCryptoPanel(self)
            self._files.closed.connect(self._close_files)
            self._files.audited.connect(self._files_audited)
            self._files.toast.connect(self._files_toast)
            self._files.use_master.connect(self._files_use_master)
            try:
                self._files.set_verify(self._auth_ok)
            except Exception:
                pass
        self._files.setGeometry(0, 0, WIN_W, WIN_H)
        self._files.show()
        self._files.raise_()
        self._files.setFocus()

    def _close_files(self) -> None:
        if self._files is not None:
            self._files.hide()
        if self._settings is not None and self._settings.isVisible():
            self._settings.setFocus()
        elif self._list is not None:
            self._list.setFocus()

    def _files_audited(self, text: str) -> None:
        try:
            self.vault.audit("file", "encrypt", "ok", detail=str(text)[:120])
        except Exception:
            pass
        if self._files is not None:
            self._files.toast.emit(str(text))

    def _files_toast(self, text: str) -> None:
        if self._list is not None:
            self._list.toast(str(text))

    def _files_use_master(self) -> None:
        """「用当前库密码」：主密码不驻留内存，所以这里只能如实说明，
        不做"偷偷记一份主密码"这种事——那比省一次输入危险得多。"""
        msg = "主密码不驻留内存：请手动输入（同一次会话内不会再问第二次）"
        if self._files is not None:
            self._files.toast.emit(msg)
        if self._list is not None:
            self._list.toast(msg)

    def _repaint_all(self) -> None:
        """切语言后把整棵树重画一遍（字都是画出来的，不需要重建控件）。"""
        for w in self.findChildren(QWidget):
            w.update()
        self.update()

    # ---- 开机自启（HKCU Run，不改系统服务）----
    _RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
    _RUN_NAME = "PwmVault"

    def _autostart_on(self) -> bool:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self._RUN_KEY) as k:
                winreg.QueryValueEx(k, self._RUN_NAME)
            return True
        except Exception:
            return False

    def _set_autostart(self, on: bool) -> None:
        import sys
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self._RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as k:
            if on:
                exe = sys.executable
                script = str(Path(__file__).resolve())
                winreg.SetValueEx(k, self._RUN_NAME, 0, winreg.REG_SZ,
                                  f'"{exe}" "{script}"')
            else:
                try:
                    winreg.DeleteValue(k, self._RUN_NAME)
                except FileNotFoundError:
                    pass

    # ---- S1：新建条目 ----
    def open_new_entry(self) -> None:
        if self._edit is None:
            from screen_edit import EditPanel

            self._edit = EditPanel(self)
            self._edit.submitted.connect(self._save_new_entry)
            self._edit.cancelled.connect(self._close_edit)
            self._edit.deleted.connect(self._delete_entry)
            _toast = getattr(self._edit, "toast_msg", None)
            if _toast is not None:                      # s8：校验/识别/照片提示
                _toast.connect(self._toast)
        self._edit_id = None
        try:
            self._edit.set_gen_len(int((self.vault.data.get("settings") or {})
                                       .get("genLength") or 20))
        except Exception:
            pass
        self._edit.reset()
        self._edit.setGeometry(0, 0, WIN_W, WIN_H)
        try:                                  # 名称→网址：拿你自己库里已有的站点来学
            self._edit.set_hint_entries(list(self.vault.entries())
                                        if self.vault is not None else [])
        except Exception:
            self._edit.set_hint_entries([])
        self._edit.show()
        self._edit.raise_()
        self._edit.focus_first()

    def _close_edit(self) -> None:
        if self._edit is not None:
            self._edit.hide()
        if self._list is not None:
            self._list.setFocus()

    def _save_new_entry(self, entry: dict) -> None:
        was_edit = bool(self._edit_id)      # _close_edit 会清掉它，先留住
        old_pwd = ""
        if self._edit_id:
            try:
                old_pwd = str((self.vault.get(self._edit_id) or {}).get("password") or "")
            except Exception:
                old_pwd = ""
        try:
            if self.vault is None:
                raise RuntimeError("库没打开")
            self.vault.upsert(entry)
            self.vault.audit("create" if not self._edit_id else "update",
                             entry.get("title", ""), "ok")
        except Exception as exc:
            if self._list is not None:
                self._list.toast(f"保存失败：{exc}")
            return
        self._close_edit()
        if self._list is not None:
            self._list.set_entries(self.vault.entries())
            msg = f"已保存「{entry['title']}」"
            if was_edit and old_pwd and old_pwd != str(entry.get("password") or ""):
                msg += " · 旧密码已收进历史"
            self._list.toast(msg)
            self._refresh_meta()

    # ---- S1：编辑 / 删除 ----
    def open_edit_entry(self, entry_id: str) -> None:
        try:
            ent = self.vault.get(entry_id) if self.vault is not None else None
        except Exception:
            ent = None
        if not ent:
            if self._list is not None:
                self._list.toast("这条读不出来")
            return
        self.open_new_entry()
        self._edit_id = entry_id
        self._edit.set_entry(ent)

    def _delete_entry(self, entry_id: str) -> None:
        try:
            ent = self.vault.get(entry_id) if self.vault is not None else None
            if not ent:
                return
            title = ent.get("title", "")
            # 软删除：移到 trash，随时还能捞回来
            import time as _t

            ent["deletedAt"] = _t.strftime("%Y-%m-%dT%H:%M:%S%z")
            self.vault.data.setdefault("trash", []).append(ent)
            self.vault.data["entries"] = [e for e in self.vault.data.get("entries", [])
                                          if e.get("id") != entry_id]
            self.vault.save()
            self.vault.audit("delete", title, "ok")
        except Exception as exc:
            if self._list is not None:
                self._list.toast(f"删除失败：{exc}")
            return
        self._close_edit()
        if self._list is not None:
            self._list.set_entries(self.vault.entries())
            self._list.toast(f"已删除「{title}」，设置 → 回收站里能恢复")
            self._refresh_meta()

    def _slide_in(self, w: QWidget) -> None:
        """从下方 48px 推到 0，260ms OutCubic——像门板被推开。"""
        from PySide6.QtCore import QPoint

        w.move(0, 48)
        anim = QPropertyAnimation(w, b"pos", self)
        anim.setDuration(260)
        anim.setStartValue(QPoint(0, 48))
        anim.setEndValue(QPoint(0, 0))
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _close_all_panels(self) -> None:
        """锁屏/退出前把手上的面板都收起来，别留一层浮在锁屏上面。"""
        for attr in ("_settings", "_trash", "_io", "_edit", "_master", "_create",
                     "_history", "_audit", "_backup", "_sync", "_support", "_recover",
                     "_profile"):
            w = getattr(self, attr, None)
            if w is None:
                continue
            try:
                w.hide()
            except Exception:
                pass

    def back_to_lock(self) -> None:
        if self._idle is not None:
            self._idle.stop()
        self._locking_by_idle = False
        try:
            self._publish_autolock(None)    # 锁上就别留着上一轮的读数
        except Exception:
            pass
        # 回锁就作废免重输窗口：下次看敏感项要重新核对主密码
        self._auth_until = 0.0
        # 锁之前先把自己放进剪贴板的那份擦掉：锁了还留着密码没道理
        try:
            self._clear_clip()
        except Exception:
            pass
        self._close_all_panels()
        # 锁上就没人看着库了，自动同步和接收都停
        try:
            self._lan_timer.stop()
        except Exception:
            pass
        # 锁上就别再开着接收端口了：端口在，配对码在内存里也没用了
        if getattr(self, "_sync", None) is not None:
            try:
                self._sync.stop_server()
            except Exception:
                pass
        try:
            if self.vault is not None:
                self.vault.lock()
        except Exception:
            pass
        if self._list is not None:
            self._list.hide()
            try:
                self._list.hide_revealed()
                self._list.set_search("")
            except Exception:
                pass
        self._lock.show()
        self._lock.reset()
        self._refresh_lock_meta()
        self._apply_lock_prefs()
        self._exp_warned = False      # 下次解锁再提醒一遍到期
        self._purged = False          # 下次解锁再清一遍回收站
        self.showNormal()
        self.raise_()
        self.activateWindow()
        _force_front(self)

    # ---- 焦点：窗口一被激活就把键盘交给当前屏，省掉"先点一下" ----
    def showEvent(self, e) -> None:
        super().showEvent(e)
        QTimer.singleShot(0, self.focus_current)
        QTimer.singleShot(150, lambda: _force_front(self))

    def changeEvent(self, e) -> None:
        from PySide6.QtCore import QEvent

        if e.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.focus_current()
        super().changeEvent(e)

    def focus_current(self) -> None:
        if self._list is not None and self._list.isVisible():
            self._list.setFocus()
        elif self._lock.isVisible():
            self._lock._door.setFocus()

    # ---- 活动计时：只在真的动手时把自动锁定推后 ----
    def eventFilter(self, obj, ev) -> bool:
        from PySide6.QtCore import QEvent as _E

        t = ev.type()
        if t in (_E.Type.MouseButtonPress, _E.Type.KeyPress, _E.Type.Wheel, _E.Type.MouseMove):
            import time as _t

            now = _t.time()
            if now - self._last_touch_push > 1.0 and self.vault is not None:
                self._last_touch_push = now
                # 到点后还有 0.6 秒缓冲：这时候动一下就把锁定撤掉（哪怕别的步骤出错）
                _lt = getattr(self, "_lock_timer", None)
                if _lt is not None and _lt.isActive():
                    _lt.stop()
                    self._locking_by_idle = False
                try:
                    self.vault.touch()
                    self._idle_warned = False
                except Exception:
                    pass
        return False

    # ---- 托盘 ----
    def install_tray(self):
        """装配系统托盘（main() 与测试共用）。"""
        from shell import Tray

        tray = Tray(self, host_unlock_on=self._host_unlock_on())
        self._tray = tray
        tray.show_requested.connect(self.show_from_tray)
        tray.lock_requested.connect(self.back_to_lock)
        tray.quit_requested.connect(self.quit_app)
        tray.sync_requested.connect(self.sync_now_from_tray)
        tray.host_unlock_requested.connect(self._tray_host_unlock)
        tray.show()

    def open_lock_prefs(self) -> None:
        """锁屏上的「设置」：解锁前改语言、看版本与数据目录。"""
        from lock_prefs import LockPrefs

        if getattr(self, "_lock_prefs", None) is None:
            self._lock_prefs = LockPrefs(self)
            self._lock_prefs.lang_changed.connect(self._on_lang_changed)
        self._lock_prefs.move((self.width() - self._lock_prefs.width()) // 2,
                              (self.height() - self._lock_prefs.height()) // 2)
        self._lock_prefs.open()

    def _on_lang_changed(self, code: str) -> None:
        """语言是画的时候现翻的，改完直接重画所有屏就生效，不用重启。"""
        for w in (self._lock, self._list, self._settings):
            try:
                if w is not None:
                    w.update()
            except Exception:
                pass
        if self._tray is not None:
            try:
                self._tray.sync_host_unlock(self._host_unlock_on())
            except Exception:
                pass

    def _tray_host_unlock(self, want: bool) -> None:
        ok, msg = self._set_host_unlock(bool(want))
        if not ok and self._tray is not None:
            self._tray.sync_host_unlock(self._host_unlock_on())
        if self._tray is not None:
            self._tray.notify("无人值守解锁", msg)

    def show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        _force_front(self)
        self.focus_current()

    # ---- 关窗 = 收进托盘（有托盘时） ----
    def closeEvent(self, e) -> None:
        if self._tray is not None and not self._quitting:
            e.ignore()
            self.hide()
            self._tray.notify("密码保险柜仍在后台", "从托盘图标可重新打开或退出")
            return
        e.accept()

    def quit_app(self) -> None:
        self._quitting = True
        try:
            if self.vault is not None:
                self.vault.lock()
        except Exception:
            pass
        from PySide6.QtWidgets import QApplication

        QApplication.instance().quit()


def _shared_mirror():
    """落盘镜像单例（巧手/Mindreach 读的那份拷贝）。"""
    import backup_mirror

    if not hasattr(_shared_mirror, "_mirror"):
        _shared_mirror._mirror = backup_mirror.Mirror()
    return _shared_mirror._mirror


def build_window(vault, shot_mode: bool = False) -> AppWindow:
    if vault is not None:
        vault.attach_mirror(_shared_mirror())
    win = AppWindow(vault)
    if shot_mode:
        win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    # 冷启动就先把锁屏那三条仪表填上真数据
    try:
        win._refresh_lock_meta()
    except Exception:
        pass
    return win


def _arg_value(argv: list[str], flag: str) -> str | None:
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


#: 选中的显示器工作区（物理像素，虚拟屏坐标）与算出来的缩放比，开窗后摆位用
_CHOSEN_SCREEN: dict = {}


def _enum_monitors() -> list[tuple[int, int, int, int]]:
    """[(left, top, width, height)] —— 每块屏的工作区，物理像素。"""
    try:
        import ctypes
        import ctypes.wintypes as wt

        user32 = ctypes.windll.user32

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                        ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

        proc = ctypes.WINFUNCTYPE(ctypes.c_int, wt.HMONITOR, wt.HDC,
                                  ctypes.POINTER(wt.RECT), wt.LPARAM)
        out: list[tuple[int, int, int, int]] = []

        def _cb(hmon, hdc, lprc, lparam):       # noqa: ANN001
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                r = mi.rcWork
                out.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
            return 1

        user32.EnumDisplayMonitors(0, None, proc(_cb), 0)      # noqa: F841
        return out
    except Exception:
        return []


def _apply_render_scale(scale: float) -> float:
    """把算出来的缩放告诉 ui_theme：小屏时它会把最小字号抬一档。

    字号阶梯本身不动，只是"最小级 × 缩放 < 12px"时自动上一档，
    版面、窗口尺寸都不改（见 ui_theme.min_level）。
    """
    try:
        import ui_theme

        ui_theme.set_render_scale(scale)
    except Exception:            # noqa: BLE001
        pass
    return scale


def _fit_scale() -> float:
    """给 Qt 一个整体缩放比，并记住该把窗口摆在哪块屏上。

    以前只看主屏高度（1080 → 0.776），结果竖屏 900×1440 上明明放得下，
    整窗还是被压小 22%，字跟着发虚发小——0.7.19 起按"哪块屏能给出最大
    倍数"来选：竖屏可用高 1392 → 1.0，画布按设计像素 1:1 落地。
    0.7.20 起再把缩放交给 ui_theme：最小级 × 缩放 < 12px 时抬级。

    必须在 QApplication 之前调用；用户自己设过 QT_SCALE_FACTOR 就不动。
    --fake-screen WxH 供测试用：只喂一块假屏，验证 1080 单屏下的字号下限。
    """
    fake = _arg_value(sys.argv, "--fake-screen")
    if fake and "x" in fake:
        try:
            fw, fh = (int(v) for v in fake.lower().split("x", 1))
        except ValueError:
            fw = fh = 0
        if fw and fh:
            s = min(1.0, (fh - 40) / WIN_H, (fw - 8) / WIN_W)
            scale = max(0.62, round(s, 3))
            _CHOSEN_SCREEN.update(scale=scale, left=0, top=0,
                                  width=fw, height=fh)
            if scale < 0.999 and not os.environ.get("QT_SCALE_FACTOR"):
                # 真按这块屏的倍数渲染，量到的字才是实际物理像素
                os.environ["QT_SCALE_FACTOR"] = str(scale)
            return _apply_render_scale(scale)

    if os.environ.get("QT_SCALE_FACTOR"):
        return _apply_render_scale(float(os.environ["QT_SCALE_FACTOR"] or 1.0))

    best: tuple[float, int, int, int, int] | None = None
    for (l, t, w, h) in _enum_monitors():
        if w < WIN_W * 0.5 or h < WIN_H * 0.5:
            continue
        s = min(1.0, (h - 40) / WIN_H, (w - 8) / WIN_W)
        # 倍数大的优先；同倍数取更高的那块，方便放整屏
        if best is None or s > best[0] + 1e-9 or (abs(s - best[0]) < 1e-9 and h > best[3]):
            best = (s, l, t, w, h)

    if best is None:
        return _apply_render_scale(1.0)

    scale = max(0.62, round(best[0], 3))
    _CHOSEN_SCREEN.update(scale=scale, left=best[1], top=best[2],
                          width=best[3], height=best[4])
    if scale < 0.999:
        os.environ["QT_SCALE_FACTOR"] = str(scale)
    return _apply_render_scale(scale)


def _place_on_chosen_screen(win) -> None:      # noqa: ANN001
    """把已 show 的窗口摆到 _fit_scale 选中的那块屏上（居中，顶部对齐）。"""
    if not _CHOSEN_SCREEN:
        return
    try:
        dpr = float(win.devicePixelRatioF() or 1.0)
        w = int(_CHOSEN_SCREEN["width"] / dpr)
        h = int(_CHOSEN_SCREEN["height"] / dpr)
        x0 = int(_CHOSEN_SCREEN["left"] / dpr)
        y0 = int(_CHOSEN_SCREEN["top"] / dpr)
        x = x0 + max(0, (w - win.width()) // 2)
        y = y0 + max(0, min(8, h - win.height()))
        win.move(x, y)
    except Exception:
        pass



def main() -> int:
    # 浏览器 native messaging：必须在 Qt 之前分流，这条通道是纯 stdio，
    # 一旦建了 QApplication 就会破坏 stdout 的二进制帧
    # 自检：识别能力到底能不能用（打包后最容易在这里掉链子，出问题先跑这个）
    if "--selftest-ocr" in sys.argv:
        if __package__ in (None, ""):
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        try:
            import ocr_extract

            ok, reason = ocr_extract.available()
            langs = []
            try:
                langs = list(ocr_extract.languages())
            except Exception:
                pass
            print(f"ocr_available={ok}")
            print(f"reason={reason}")
            print(f"languages={langs}")
        except Exception as exc:                       # noqa: BLE001
            print(f"ocr_available=False\nreason={exc}")
        return 0

    # 给 AI / Agent 用的两个外壳：MCP（stdio）与命令行。
    # 都不碰库，只把请求转给正在运行的主窗口（库在那边解锁着）。
    if "--mcp" in sys.argv or "--agent" in sys.argv:
        if __package__ in (None, ""):
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        _pwm_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PwmVault")
        if not os.path.isdir(_pwm_root) and getattr(sys, "frozen", False):
            _pwm_root = os.path.join(getattr(sys, "_MEIPASS", ""), "PwmVault")
        if not os.path.isdir(_pwm_root):
            _pwm_root = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "PwmVault")
        if _pwm_root not in sys.path:
            sys.path.insert(0, _pwm_root)
        if "--mcp" in sys.argv:
            from pwm import mcp_server

            return mcp_server.main([a for a in sys.argv[1:] if a != "--mcp"])
        rest = sys.argv[sys.argv.index("--agent") + 1:]
        from pwm import agentcli

        return agentcli.run(rest)

    # 给巧手等 Agent 用的常驻票据服务（127.0.0.1:47851，ticket→fill）。
    # 必须在 Qt 之前分流：这条通道是纯回环服务，不建 QApplication、不开窗。
    # 与 pwm CLI 的 `serve` 复用同一套实现（pwm.cli.cmd_serve）。
    if "--serve" in sys.argv:
        if __package__ in (None, ""):
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        _pwm_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PwmVault")
        if not os.path.isdir(_pwm_root) and getattr(sys, "frozen", False):
            _pwm_root = os.path.join(getattr(sys, "_MEIPASS", ""), "PwmVault")
        if not os.path.isdir(_pwm_root):
            _pwm_root = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "PwmVault")
        if _pwm_root not in sys.path:
            sys.path.insert(0, _pwm_root)
        rest = [a for a in sys.argv[1:] if a != "--serve"]
        _port = _arg_value(rest, "--port")
        from pwm import cli as pwm_cli

        return pwm_cli.cmd_serve({"home": _arg_value(rest, "--home") or None,
                                  "port": int(_port) if _port else 47851})

    if "--native-host" in sys.argv:
        if __package__ in (None, ""):
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import native_host

        return native_host.main([a for a in sys.argv[1:] if a != "--native-host"])

    # 浏览器自动填充的注册表登记（安装/卸载时由安装包调，也可手动跑）
    for flag in ("--register-bridge", "--unregister-bridge", "--bridge-status"):
        if flag in sys.argv:
            if __package__ in (None, ""):
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import native_install

            rest = [a for a in sys.argv[1:] if a != flag]
            if flag == "--register-bridge":
                return native_install.register(_arg_value(rest, "--exe") or None)
            if flag == "--unregister-bridge":
                return native_install.unregister()
            return native_install.status()

    import applog
    from version import DISPLAY as _ver

    log = applog.setup()
    applog.install_excepthook()
    log.info("启动 %s frozen=%s argv=%s", _ver, getattr(sys, "frozen", False), sys.argv[1:])

    argv = sys.argv
    # 界面画布是给竖屏 900×1440 设计的（760×1340）。搬到 1080p 主屏上会超出屏幕，
    # 所以开窗前按屏幕高度自动缩一档：整块等比缩小，坐标和排版不用改。
    _fit_scale()
    app = QApplication(argv)
    app.setStyle("Fusion")
    _apply_palette(app)
    # 界面语言：先读上次的选择，再给 QPainter 挂翻译（没选过就是中文）
    try:
        import i18n

        i18n.load_pref()
        i18n.install()
    except Exception as _exc:      # 语言出问题不能连累程序启动
        log.warning("i18n 初始化失败：%s", _exc)
    app.aboutToQuit.connect(lambda: log.info("退出"))

    def _arg(flag: str) -> str | None:
        if flag in argv:
            i = argv.index(flag)
            if i + 1 < len(argv):
                return argv[i + 1]
        return None

    shot = _arg("--shot")
    shot_list = _arg("--shot-list")
    # 其他屏的离屏截图：--shot-screen settings|audit|trash|io|sync|backup|support|master
    shot_screen = _arg("--shot-screen")

    # 离屏截图不参与单实例，否则和正在跑的窗口抢名字
    if not (shot or shot_list or shot_screen):
        from shell import SingleInstance

        inst = SingleInstance()
        if not inst.try_become_primary():
            print("密码保险柜已在运行，已把主窗口叫到前面。")
            return 0

    vault = open_vault(force_demo="--demo" in argv)

    # 无人值守：开了「托管解锁（给巧手）」就自开库，不必有人守在这里敲主密码。
    # 失败只记日志，照旧走锁屏，不静默放行。
    host_unlock_state = try_host_unlock_gui(vault)
    log.info("托管解锁：%s", host_unlock_state)

    win = build_window(vault, shot_mode=bool(shot or shot_list or shot_screen))

    if host_unlock_state == "ok":
        try:
            win._lock.show_ok()
            win.show_list(animate=False)
        except Exception as exc:                           # noqa: BLE001
            log.warning("托管解锁后没切到列表屏：%s", exc)

    # 浏览器扩展的本机桥：只在本机命名管道上答「站点匹配到哪几条」，
    # 库没解锁就一律回 locked。令牌只落当前用户的 LOCALAPPDATA。
    bridge_srv = None
    if not (shot or shot_list or shot_screen):
        try:
            import bridge as _bridge

            _bridge.ensure_token()
            bridge_srv = _bridge.make_server(vault, parent=app)
            app.aboutToQuit.connect(bridge_srv.stop)
            log.info("本机桥已开：%s", _bridge.PIPE_NAME)
        except Exception as exc:                       # noqa: BLE001
            log.warning("本机桥没起来（自动填充会不可用）：%s", exc)

    # 回环 HTTP 桥：扩展现在走这条（不依赖注册表，MSIX 打包后也能用）
    http_srv = None
    if not (shot or shot_list or shot_screen):
        try:
            import bridge_http as _bridge_http

            http_srv = _bridge_http.make_http_bridge(vault, parent=app)
            if http_srv is None:
                log.warning("回环 HTTP 桥没起来（端口都被占）：自动填充会不可用")
            else:
                app.aboutToQuit.connect(http_srv.stop)
                log.info("回环 HTTP 桥已开：127.0.0.1:%s", http_srv.port)
        except Exception as exc:                       # noqa: BLE001
            log.warning("回环 HTTP 桥没起来：%s", exc)

    # 给 AI / Agent 用的本机通道。始终监听回环（需要 token 才应答），
    # 是否真放行由 agent.json 里的总开关决定，这样用户在设置页拨开关即刻生效。
    agent_srv = None
    if not (shot or shot_list or shot_screen):
        try:
            import agent_bridge as _agent_bridge
            from pwm import agentserve as _agentserve

            _agent_home = os.path.dirname(vault.path) if vault is not None else ""
            if _agent_home:
                def _site_hint(title):
                    """名称→更贴的登录页（老条目常把主页存成网址）。"""
                    try:
                        import site_hints as _sh
                        return _sh.suggest(str(title or ""))[0]
                    except Exception:                # noqa: BLE001
                        return ""
                from pwm.audit import AuditLog as _AuditLog

                # 审计要写进库目录的 logs/audit.jsonl（跟 pwm service 同一本账）。
                # 以前这里传的是界面上的「安全面板」控件，控件没打开时 audit 就是
                # None，Agent 通道的读写其实一直没落账。
                _agent_audit = _AuditLog(os.path.join(_agent_home, "logs", "audit.jsonl"))
                agent_srv = _agent_bridge.make_agent_bridge(
                    lambda: win.vault, home=_agent_home, parent=app,
                    audit=_agent_audit, hint=_site_hint,
                    unlocker=lambda: auto_unlock_for_agent(win))
                if agent_srv is None:
                    log.warning("AI 通道没起来（端口都被占）")
                else:
                    app.aboutToQuit.connect(agent_srv.stop)
                    win._agent_srv = agent_srv
                    win._agent_home = _agent_home
                    log.info("AI 通道已开：127.0.0.1:%s", agent_srv.port)
        except Exception as exc:                       # noqa: BLE001
            log.warning("AI 通道没起来：%s", exc)

    if shot or shot_list or shot_screen:
        win.show()
        # 截图窗口也要落在指定屏幕上：不给 --pos 就按"最大倍数额"摆，
        # 免得验收时闪在主屏（截的是 grab()，位置只影响这一瞬的可见区域）
        _shot_pos = _arg("--pos")
        if _shot_pos:
            try:
                _px, _py = (int(v) for v in _shot_pos.split(","))
                win.move(_px, _py)
            except ValueError:
                print(f"[warn] --pos 需要 x,y，收到 {_shot_pos!r}")
        else:
            _place_on_chosen_screen(win)
        app.processEvents()
        _shot_wait = 0.8 if (shot_screen or "").strip().lower() == "settings" else 0.0
        app.processEvents()
        if hasattr(win, "_lock"):
            # 离屏截图必须干净：清掉任何可能溜进输入槽的按键
            win._lock._door.clear()
        app.processEvents()
        if "--focus" in argv and hasattr(win, "_lock"):
            win._lock._door.setFocus()
            app.processEvents()
        if "--err" in argv and hasattr(win, "_lock"):
            # 冻结在满红态，用来截"密码错"这一帧
            d = win._lock._door
            win._lock.show_error("主密码不对，请重试")
            d._buf = "wrongpass"     # show_error 会清空，清完再塞回去
            d._flash = 1.0
            d._shake = 0.28
            app.processEvents()
        if shot_list or shot_screen:
            if vault is not None:
                try:
                    from demo_lib import DEMO_MASTER

                    if not vault.unlocked:
                        vault.unlock(DEMO_MASTER)
                except Exception as exc:
                    print(f"[warn] 自动解锁失败：{exc}")
            win._lock.show_ok()
            win.show_list(animate=False)
            _idle_s = _arg("--idle")      # 验收用：把“闲置多少秒”拨快，看倒计时/到点锁定
            if _idle_s:
                try:
                    import time as _tm

                    win.vault._last_touch = _tm.time() - float(_idle_s)
                    win._check_idle()
                    app.processEvents()
                except Exception as exc:
                    print(f"[warn] 拨闲置失败：{exc}")
            if shot_screen:
                _scr = shot_screen.strip().lower()
                _open = {
                    "settings": win.open_settings,
                    "audit": win.open_audit,
                    "trash": win.open_trash,
                    "io": win.open_io,
                    "sync": win.open_sync,
                    "backup": win.open_backup,
                    "support": win.open_support,
                    "master": win.open_change_master,
                    "new": win.open_new_entry,
                    "recover": win.open_recover,
                    "profile": win.open_profile,
                    "files": win.open_files,
                }.get(_scr)
                if _open is None:
                    print(f"[warn] 不认识的屏：{_scr}")
                else:
                    try:
                        _open()
                    except Exception as exc:
                        print(f"[warn] 打开 {_scr} 失败：{exc}")
        app.processEvents()
        # 设置页的联动/AI 状态是后台线程探的：截图前给它一点时间把字填上，
        # 否则验收图里会定在"探测中…"那一帧。
        if _shot_wait:
            import time as _tw

            _end = _tw.perf_counter() + _shot_wait
            while _tw.perf_counter() < _end:
                app.processEvents()
                _tw.sleep(0.02)
        QTimer.singleShot(0, lambda: None)
        pix = win.grab()
        target = (shot if shot_screen else (shot or shot_list or shot_screen))
        ok = pix.save(target, "PNG")
        print(f"shot={'ok' if ok else 'FAILED'} size={pix.width()}x{pix.height()} -> {target}")
        return 0 if ok else 1

    if "--top" in argv:
        win.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    win.show()
    _dark_title_bar(win)
    # 先按"哪块屏能给出最大倍数"摆好，再让 --pos 覆盖
    if "--pos" not in argv:
        _place_on_chosen_screen(win)

    # 第一次用：真实库还没建，直接把「设定主密码」推到前面
    if "--trash" in argv:
        QTimer.singleShot(1800, win.open_trash)
    if "--reveal" in argv:
        def _do_reveal() -> None:
            win._list._sel_key = ("item", 0, 0)
            eid = win._list._entry_id(win._list._sel_key)
            if eid:
                win._reveal_entry(eid)
        QTimer.singleShot(1800, _do_reveal)
    if "--search" in argv:
        _kw = _arg("--search") or ""
        QTimer.singleShot(1800, lambda: win._list.set_search(_kw))
    if "--settings" in argv:
        QTimer.singleShot(1800, win.open_settings)

    if (not (shot or shot_list) and "--demo" not in argv
            and vault is not None and not vault.exists):
        QTimer.singleShot(700, win.open_create_master)

    # 启动稳定后把设置页建好（不显示）：第一次点"设置"不必现造面板、现探注册表
    if not (shot or shot_list or shot_screen):
        QTimer.singleShot(1500, win.prewarm_settings)

    pos = _arg("--pos")
    if pos:
        try:
            px, py = (int(v) for v in pos.split(","))
            win.move(px, py)
        except ValueError:
            print(f"[warn] --pos 需要 x,y，收到 {pos!r}")

    # 自测用：无人值守时直接走一遍真实解锁（仍经过 vault.unlock 校验）
    unlock_pwd = _arg("--unlock")
    if unlock_pwd is not None:
        QTimer.singleShot(400, lambda: win._try_unlock(unlock_pwd))

    # 自测用：解锁后直接打开第 N 条的编辑面板，用于真窗口截图（走的仍是 open_edit_entry）
    edit_arg = _arg("--edit")
    if edit_arg is not None:
        def _open_edit_after() -> None:
            try:
                entries = vault.entries() if vault is not None else []
                ent = entries[int(edit_arg)] if edit_arg.isdigit() else vault.get(edit_arg)
                if ent:
                    win.open_edit_entry(ent["id"])
                else:
                    print(f"[warn] --edit {edit_arg} 找不到条目")
            except Exception as exc:
                print(f"[warn] --edit 失败：{exc}")

        QTimer.singleShot(1600, _open_edit_after)

    # 自测用：解锁后直接打开导入导出面板（真窗口截图）
    if "--io" in argv:
        def _open_io_after() -> None:
            win.open_io()
            stage = _arg("--io-import")
            if stage:
                win._io.stage_import(stage)

        QTimer.singleShot(1800, _open_io_after)

    # 锁定快捷键（设置里开了才占）
    try:
        win.apply_hotkey(bool((vault.data or {}).get("settings", {}).get("hotkey"))
                         if vault is not None and vault.unlocked else False)
    except Exception:
        pass

    # 托盘 + 单实例唤醒
    win.install_tray()
    inst.activated.connect(win.show_from_tray)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())


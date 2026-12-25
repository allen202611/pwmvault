"""给 AI / Agent 用的本机通道（回环 HTTP）。

为什么单独一条：浏览器扩展那条桥是**只读**的（只答"这个站有几条"），
AI 需要的是"取账号密码 / 取动态码"，权限和审计都不同，混在一起会互相松绑。

三条外壳（MCP / HTTP / 命令行）都打到这里，所以策略只需要在一处生效：
1. 总开关关着 -> 一律拒绝
2. 首字母：未信任的客户端先弹一次授权（允许一次 / 允许并记住 / 拒绝）
3. 明文密码还要额外一道：设置里「允许读取密码」+ 该客户端被信任为可读密码
4. 每次读写都进审计（谁、哪个站、给了什么级别），不记密码本身
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from pwm import agentserve

DEFAULT_PORTS = agentserve.DEFAULT_PORTS
MAX_BODY = 64 * 1024
RATE_LIMIT = 40          # 每分钟
RATE_WINDOW = 60.0

log = logging.getLogger("pwmvault.agent")


class _Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"
    daemon_threads = True


class AgentBridge:
    def __init__(self, vault, home: Optional[str] = None, ports=DEFAULT_PORTS,
                 parent=None, quiet: bool = True, audit=None, toast=None,
                 hint=None, unlocker=None) -> None:
        # vault 可以是实例，也可以是「取当前库」的可调用对象：
        # 主程序换库/重新解锁后实例会变，固定实例会让 AI 通道一直看到旧库。
        self.vault = vault
        # hint(title)->url：老条目把主页存成网址时，给 AI 补一个更贴的登录页
        self.hint = hint
        # unlocker()->str：到点自动锁定之后，Agent 来敲门时按 host_unlock.seal
        # 静默再解一次（不弹主密码）。人手动锁定仍然有效，这条只在
        # 「未解锁 + 托管解锁开关打开 + 封包对得上」时才动。
        self.unlocker = unlocker
        self._unlock_fail_at = 0.0
        self._unlock_state = ""
        self.home = os.path.abspath(home or os.path.expanduser("~"))
        self.ports = tuple(ports)
        self.quiet = quiet
        self.audit = audit
        self.toast = toast
        self.port: Optional[int] = None
        self._httpd: Optional[_Server] = None
        self._thread: Optional[threading.Thread] = None
        self._disp = None
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        self._prompted: dict[str, float] = {}
        if parent is not None:
            self._disp = _make_dispatcher(parent, self)

    def _v(self):
        """当前库实例（跟着主程序走）。"""
        v = self.vault
        if callable(v):
            try:
                v = v()
            except Exception:                     # noqa: BLE001
                return None
        return v

    # ---------------- 生命周期 ----------------

    def start(self) -> int:
        cfg = agentserve.load_cfg(self.home)
        env = os.environ.get("PWM_AGENT_PORT", "").strip()
        cands = (int(env),) if env.isdigit() else self.ports
        last: Optional[Exception] = None
        for port in cands:
            try:
                httpd = _Server(("127.0.0.1", port), self._handler())
            except OSError as exc:
                last = exc
                continue
            self._httpd, self.port = httpd, port
            self._thread = threading.Thread(target=httpd.serve_forever,
                                            name="pwm-agent-http", daemon=True)
            self._thread.start()
            # 端口要写进 agent.json，否则外面的 MCP / 命令行找不到路。
            # token 只在那道总闸打开过之后才存在，所以这里跟着 token 走。
            if cfg.get("token"):
                cfg["port"] = port
                agentserve.save_cfg(self.home, cfg)
            return port
        raise OSError(f"AI 通道端口都不可用：{cands}") from last

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:                              # noqa: BLE001
                pass
            self._httpd = None
        self.port = None

    @property
    def running(self) -> bool:
        return self._httpd is not None

    # ---------------- 主线程转发 ----------------

    def _silent_unlock(self) -> str:
        """到点自动锁定后，Agent 来敲门时按封包静默再解一次。

        只在「库确实锁着」时动手；人手动锁定后下一个 Agent 请求也会重新解开，
        这是刻意的（无人值守场景不能等人回来敲主密码），但只在托管解锁开关
        打开、且 DPAPI 封包对得上当前库时才成立。失败退避 30 秒，避免每次
        请求都去撞一次 DPAPI。
        """
        if self.unlocker is None:
            log.info("静默解锁：没有挂 unlocker，跳过")
            return ""
        v = self._v()
        if v is None or getattr(v, "unlocked", False):
            log.info("静默解锁：库已解锁或没有库，跳过（unlocked=%s）", getattr(v, "unlocked", None))
            return ""
        now = time.monotonic()
        if self._unlock_fail_at and now - self._unlock_fail_at < 30.0:
            log.info("静默解锁：上次失败 %.0fs 前，退避中", now - self._unlock_fail_at)
            return ""
        try:
            state = str(self.unlocker() or "")
        except Exception as exc:                           # noqa: BLE001
            state = f"{exc.__class__.__name__}: {exc}"
        log.info("静默解锁：unlocker 返回 %s", state)
        self._unlock_state = state
        if state != "ok":
            if state not in ("disabled", "no-vault", "no-config", "no-home", "already"):
                self._unlock_fail_at = now
        return state

    def _run(self, request: dict) -> dict:
        """只在主线程执行：能安全碰库，也能弹授权框。"""
        action = str(request.get("action") or "")
        client = str(request.get("client") or "").strip()[:60] or "未知程序"
        params = request.get("params") or {}
        cfg = agentserve.load_cfg(self.home)

        if not cfg.get("enabled"):
            return {"ok": False, "result": "disabled",
                    "error": "密码保险柜还没允许 AI 调用。打开密码保险柜 → 设置 → 给 AI 用 → 打开开关。"}

        # 库被自动锁定后，Agent 仍要能干活：按托管解锁封包静默解开，不问主密码。
        unlock_state = self._silent_unlock()
        if unlock_state == "ok":
            self._log(client, action, "unlock", "", "托管解锁封包静默解开（自动锁定后）")

        if action == "status":
            out = agentserve.status(self._v(), self.home)
            out["client"] = client
            out["trusted"] = agentserve.client_state(cfg, client)["trusted"]
            out["host_unlock"] = self._unlock_state
            return out

        # 未信任的客户端：先问一次人
        state = agentserve.client_state(cfg, client)
        wants_plain = action == "get"
        if not state["trusted"]:
            verdict = self._ask_user(client, wants_plain)
            if verdict == "deny":
                self._log(client, action, "denied", "", "用户拒绝授权")
                return {"ok": False, "result": "denied",
                        "error": f"用户拒绝了「{client}」使用密码保险柜"}
            agentserve.trust_client(self.home, client,
                                    allow_plain=(verdict == "always" and wants_plain))
            self._log(client, action, "trust", "", f"授权结果={verdict}")
            cfg = agentserve.load_cfg(self.home)
            state = agentserve.client_state(cfg, client)

        if action == "search":
            out = agentserve.search(self._v(), str(params.get("query") or ""),
                                    int(params.get("limit") or 12), hint=self.hint)
            self._log(client, action, "ok" if out.get("ok") else "denied",
                      str(params.get("query") or ""), f"{out.get('count', 0)} 条")
            return out

        if action == "otp":
            out = agentserve.otp(self._v(), str(params.get("site") or ""),
                                 str(params.get("account") or ""), hint=self.hint)
            self._log(client, action, "ok" if out.get("ok") else "denied",
                      str(params.get("site") or ""), str(out.get("result") or ""))
            return out

        if action == "get":
            allow = bool(cfg.get("allowPlain")) and bool(state.get("allowPlain"))
            if not allow:
                self._log(client, action, "denied", str(params.get("site") or ""),
                          "未开启读密码或该客户端无权读密码")
                return {"ok": False, "result": "denied",
                        "error": ("读取密码没开。请用户打开密码保险柜 → 设置 → 给 AI 用 → 打开"
                                  "「允许读取密码」，并允许「%s」读密码。" % client)}
            out = agentserve.get(self._v(), self.home, str(params.get("site") or ""),
                                 str(params.get("account") or ""),
                                 bool(params.get("withOtp", True)), allow_plain=True,
                                 hint=self.hint)
            self._log(client, action, "ok" if out.get("ok") else "denied",
                      str(params.get("site") or ""),
                      "已交密码" if out.get("ok") else str(out.get("result") or ""))
            return out

        return {"ok": False, "error": f"没有这个动作：{action}"}

    def _ask_user(self, client: str, wants_plain: bool) -> str:
        """弹一次授权。返回 once / always / deny。没有界面就退回 deny。"""
        now = time.monotonic()
        with self._lock:
            last = self._prompted.get(client, 0.0)
            if now - last < 3.0:                # 3 秒内同一个客户端的并发请求只问一次
                return "deny"
            self._prompted[client] = now
        try:
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QApplication, QMessageBox
        except Exception:                                  # noqa: BLE001
            return "deny"
        if QApplication.instance() is None:
            return "deny"
        box = QMessageBox()
        box.setWindowTitle("密码保险柜 · 授权")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"「{client}」想使用你的密码保险柜")
        detail = ("它能看到你保存了哪些账号" + ("，并且读取密码本身" if wants_plain else "")
                  + "。密码只会交给它去完成你交代的登录，不会被上传。")
        box.setInformativeText(detail)
        b_once = box.addButton("允许这一次", QMessageBox.ButtonRole.AcceptRole)
        b_always = box.addButton("允许并记住", QMessageBox.ButtonRole.AcceptRole)
        b_deny = box.addButton("拒绝", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_always)
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        box.exec()
        clicked = box.clickedButton()
        if clicked is b_always:
            return "always"
        if clicked is b_once:
            return "once"
        if clicked is b_deny:
            return "deny"
        return "deny"

    def _log(self, client: str, action: str, outcome: str, target: str, detail: str) -> None:
        try:
            if self.audit is not None:
                self.audit.write(f"ai:{client}", f"agent-{action}", outcome,
                                 target=target, detail=detail)
        except Exception:                                  # noqa: BLE001
            pass

    # ---------------- HTTP ----------------

    def _allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits.setdefault(key, [])
            cutoff = now - RATE_WINDOW
            while bucket and bucket[0] < cutoff:
                bucket.pop(0)
            if len(bucket) >= RATE_LIMIT:
                return False
            bucket.append(now)
            return True

    def _handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "PwmAgent/1"
            sys_version = ""
            protocol_version = "HTTP/1.1"
            timeout = 60

            def log_message(self, fmt, *args):             # noqa: A003
                if not outer.quiet:
                    BaseHTTPRequestHandler.log_message(self, fmt, *args)

            def _send(self, code: int, payload: dict) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                except Exception:                          # noqa: BLE001
                    pass

            def _local_only(self) -> bool:
                host = (self.headers.get("Host") or "").lower()
                if not host:
                    return False
                return host.split(":")[0] in ("127.0.0.1", "localhost", "[::1]")

            def do_GET(self):                              # noqa: N802
                if self.path.startswith("/agent/ping"):
                    self._send(200, {"ok": True, "service": "pwm-agent", "port": outer.port})
                    return
                self._send(404, {"ok": False, "error": "not_found"})

            def do_POST(self):                             # noqa: N802
                if not self._local_only():
                    self._send(403, {"ok": False, "error": "bad_host"})
                    return
                if not outer._allow(self.client_address[0]):
                    self._send(429, {"ok": False, "error": "rate_limited"})
                    return
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = 0
                if length <= 0 or length > MAX_BODY:
                    self._send(400, {"ok": False, "error": "bad_length"})
                    return
                raw = self.rfile.read(length)
                try:
                    body = json.loads(raw.decode("utf-8") or "{}")
                except (ValueError, UnicodeDecodeError):
                    self._send(400, {"ok": False, "error": "bad_json"})
                    return
                if not isinstance(body, dict):
                    self._send(400, {"ok": False, "error": "bad_json"})
                    return
                cfg = agentserve.load_cfg(outer.home)
                token = str(self.headers.get("X-Pwm-Token") or "").strip()
                if not token:
                    auth = str(self.headers.get("Authorization") or "")
                    if auth.lower().startswith("bearer "):
                        token = auth[7:].strip()
                if not cfg.get("token") or token != cfg["token"]:
                    self._send(401, {"ok": False, "error": "bad_token"})
                    return
                path = self.path.split("?")[0].rstrip("/")
                action = path.rsplit("/", 1)[-1]
                from urllib.parse import unquote

                request = {
                    "action": action,
                    "client": unquote(str(self.headers.get("X-Pwm-Client") or "").strip()),
                    "params": body,
                }
                self._send(200, outer._dispatch(request))

            def do_OPTIONS(self):                          # noqa: N802
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()

        return Handler

    def _dispatch(self, request: dict) -> dict:
        if self._disp is None:                             # 没有界面：直连（测试用）
            try:
                return self._run(request)
            except Exception as exc:                       # noqa: BLE001
                return {"ok": False, "error": "internal", "detail": str(exc)[:200]}
        from PySide6.QtCore import Q_ARG, QMetaObject, Q_RETURN_ARG, Qt

        payload = json.dumps(request, ensure_ascii=False)
        try:
            raw = QMetaObject.invokeMethod(
                self._disp, "handle", Qt.ConnectionType.BlockingQueuedConnection,
                Q_RETURN_ARG(str), Q_ARG(str, payload),
            )
            return json.loads(raw) if raw else {"ok": False, "error": "no_result"}
        except Exception as exc:                           # noqa: BLE001
            return {"ok": False, "error": "busy", "detail": str(exc)[:120]}


def _make_dispatcher(parent, bridge: AgentBridge):
    try:
        from PySide6.QtCore import QObject, Slot
    except Exception:                                      # noqa: BLE001
        return None

    class _Dispatcher(QObject):
        @Slot(str, result=str)
        def handle(self, payload: str) -> str:             # 只在主线程执行
            try:
                req = json.loads(payload)
            except Exception:                              # noqa: BLE001
                return json.dumps({"ok": False, "error": "bad_json"})
            try:
                res = bridge._run(req if isinstance(req, dict) else {})
            except Exception as exc:                       # noqa: BLE001
                res = {"ok": False, "error": "internal", "detail": str(exc)[:200]}
            return json.dumps(res, ensure_ascii=False)

    return _Dispatcher(parent)


def make_agent_bridge(vault, home=None, parent=None, audit=None, quiet=True, hint=None,
                      unlocker=None):
    srv = AgentBridge(vault, home=home, parent=parent, audit=audit, quiet=quiet,
                      hint=hint, unlocker=unlocker)
    try:
        srv.start()
    except OSError:
        return None
    return srv

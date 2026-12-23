"""本机回环 HTTP 桥：原生消息（native messaging）的替代通道。

为什么要有它
------------
打包成 MSIX（上 Microsoft Store 用）后，包内 exe 在 WindowsApps 下，
浏览器不能像普通程序那样用管道把它拉起，原生消息基本走不通；
而且原生消息要求给每个浏览器各写一条注册表，安装多一步、卸载要清残留。

怎么保安全（与原生消息持平）
--------------------------
1. 只绑 127.0.0.1，远程不可达；Host 头必须是回环，防 DNS rebinding。
2. 只认白名单 Origin（固定扩展 ID）；网页无法伪造 Origin，
   所以网页/其它站点拿不到数据。
3. 非预检请求必须带 X-PwmVault-Bridge: 1，强制走 CORS 预检。
4. 库没解锁一律 423，不代解密；主密码永远不经过这条通道。
5. 只开放两个只读端点（/ping、/match），没有写接口。
6. 返回字段沿用 bridge.handle 的口径，不回 history、不回回收站。

线程模型
--------
HTTP 在独立线程，vault 只允许在 Qt 主线程访问 → 通过 QMetaObject 的
BlockingQueuedConnection 回到主线程执行，和界面互斥，避免读写竞争。
没有 Qt（单元测试/命令行）时退化为直接调用。
"""
from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import bridge as _bridge
from extinfo import EXT_ID

DEFAULT_PORTS = (47870, 47871, 47872, 47873, 47874)
REQUIRE_HEADER = "X-PwmVault-Bridge"
MAX_PATH = 512
MAX_HOST_LEN = 255
RATE_LIMIT = 30
RATE_WINDOW = 1.0


def allowed_origins() -> set[str]:
    # Chrome / Edge / 其它 Chromium 都用 chrome-extension://<id>
    return {f"chrome-extension://{EXT_ID}", f"extension://{EXT_ID}"}


class _RateLimiter:
    def __init__(self, limit: int = RATE_LIMIT, window: float = RATE_WINDOW) -> None:
        self._limit, self._window = limit, window
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits.setdefault(key, [])
            cutoff = now - self._window
            while bucket and bucket[0] < cutoff:
                bucket.pop(0)
            if len(bucket) >= self._limit:
                return False
            bucket.append(now)
            return True


def make_dispatcher(parent=None):
    """把 HTTP 线程的调用排队回 Qt 主线程执行。没有 PySide6 就返回 None。"""
    try:
        from PySide6.QtCore import QObject, Slot
    except Exception:
        return None

    class _Dispatcher(QObject):
        @Slot(str, result=str)
        def handle(self, payload: str) -> str:      # 只在主线程执行
            try:
                req = json.loads(payload)
            except Exception:
                return json.dumps({"ok": False, "error": "bad_json"})
            try:
                res = _bridge.handle(self._vault, req if isinstance(req, dict) else {})
            except Exception as exc:                # noqa: BLE001
                res = {"ok": False, "error": "internal", "detail": str(exc)[:200]}
            return json.dumps(res, ensure_ascii=False)

    return _Dispatcher(parent)


class _Server(ThreadingHTTPServer):
    """只监听回环的 HTTP 服务。

    Windows 上 SO_REUSEADDR 语义宽松：另一个进程正占着这个端口时，第二次 bind
    仍然会「成功」，但连接实际被老进程拿走。真机上就出现过「新版本以为桥起来了，
    扩展却问到旧实例」。所以 Windows 下关掉地址复用：端口被占就抛 OSError，
    由 start() 换下一个候选端口。
    """

    allow_reuse_address = os.name != "nt"
    daemon_threads = True


class HttpBridge:
    def __init__(self, vault, ports=DEFAULT_PORTS, parent=None, quiet=True,
                 use_qt: bool | None = None) -> None:
        self.vault = vault
        self.ports = tuple(ports)
        self.quiet = quiet
        self.port: int | None = None
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._limiter = _RateLimiter()
        self._disp = None
        if use_qt is not False:
            self._disp = make_dispatcher(parent=parent)
        if self._disp is not None:
            self._disp._vault = vault

    # ---------------- 生命周期 ----------------
    def start(self) -> int:
        env = os.environ.get("PWM_BRIDGE_PORT", "").strip()
        cands = (int(env),) if env.isdigit() else self.ports
        last: Exception | None = None
        for port in cands:
            try:
                httpd = _Server(("127.0.0.1", port), self._handler())
            except OSError as exc:
                last = exc
                continue
            httpd.daemon_threads = True
            self._httpd, self.port = httpd, port
            self._thread = threading.Thread(
                target=httpd.serve_forever, name="pwm-bridge-http", daemon=True
            )
            self._thread.start()
            return port
        raise OSError(f"桥端口都不可用：{cands}") from last

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
        self.port = None

    @property
    def running(self) -> bool:
        return self._httpd is not None

    # ---------------- 主线程转发 ----------------
    def _dispatch(self, request: dict) -> dict:
        if self._disp is None:                  # 无 Qt：直连（测试/命令行）
            try:
                return _bridge.handle(self.vault, request)
            except Exception as exc:            # noqa: BLE001
                return {"ok": False, "error": "internal", "detail": str(exc)[:200]}
        from PySide6.QtCore import (  # 局部导入，避免无 Qt 时炸
            Q_ARG,
            QMetaObject,
            Q_RETURN_ARG,
            Qt,
        )

        payload = json.dumps(request, ensure_ascii=False)
        try:
            raw = QMetaObject.invokeMethod(
                self._disp, "handle", Qt.BlockingQueuedConnection,
                Q_RETURN_ARG(str), Q_ARG(str, payload),
            )
            return json.loads(raw) if raw else {"ok": False, "error": "no_result"}
        except Exception as exc:                # noqa: BLE001
            return {"ok": False, "error": "busy", "detail": str(exc)[:120]}

    # ---------------- HTTP ----------------
    def _handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "PwmBridge/2"
            sys_version = ""
            protocol_version = "HTTP/1.1"
            timeout = 10

            def log_message(self, fmt, *args):   # 静音，绝不把请求内容写日志
                if not outer.quiet:
                    BaseHTTPRequestHandler.log_message(self, fmt, *args)

            def _send(self, code: int, payload: dict) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Access-Control-Allow-Origin",
                                 self.headers.get("Origin", ""))
                self.send_header("Vary", "Origin")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except Exception:
                    pass

            def _host_ok(self) -> bool:
                host = (self.headers.get("Host") or "").lower()
                if not host or len(host) > MAX_HOST_LEN:
                    return False
                return host.split(":")[0] in ("127.0.0.1", "localhost", "[::1]")

            def _origin_ok(self) -> bool:
                """浏览器扩展走 host_permissions 直连时**不带 Origin**（实测 Edge/Chromium 都如此），
                所以放行「没有 Origin」的请求；带了 Origin 就必须是我们的扩展。

                强度说明：同用户的其它程序也能不带 Origin 调本机端口——但它本来就能读
                %LOCALAPPDATA%\\PwmVault\\bridge.token，两者是同一档；网页请求一定会带
                Origin，且带自定义头必走预检，所以网页这条路是关死的。
                """
                origin = (self.headers.get("Origin") or "").strip()
                return origin == "" or origin in allowed_origins()

            def _guard(self, need_header: bool = True) -> bool:
                if not outer._limiter.allow(self.client_address[0]):
                    self._send(429, {"ok": False, "error": "rate_limited"})
                    return False
                if not self._host_ok():
                    self._send(403, {"ok": False, "error": "bad_host"})
                    return False
                if not self._origin_ok():
                    # 把看到的 Origin 回给调用方，方便排查“扩展被拒”这类现场问题；
                    # 里面没有秘密，也不回显请求内容。
                    self._send(403, {"ok": False, "error": "bad_origin",
                                     "seen": (self.headers.get("Origin") or "")[:120]})
                    return False
                if need_header and self.headers.get(REQUIRE_HEADER) != "1":
                    self._send(400, {"ok": False, "error": "missing_header"})
                    return False
                return True

            def do_OPTIONS(self):                # noqa: N802
                if not self._host_ok() or not self._origin_ok():
                    self._send(403, {"ok": False, "error": "bad_origin"})
                    return
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin",
                                 self.headers.get("Origin", ""))
                self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
                self.send_header(
                    "Access-Control-Allow-Headers", f"{REQUIRE_HEADER}, Content-Type")
                self.send_header("Access-Control-Max-Age", "600")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):                    # noqa: N802
                if len(self.path) > MAX_PATH:
                    self._send(414, {"ok": False, "error": "too_long"})
                    return
                url = urlparse(self.path)
                if url.path == "/ping":
                    if not self._guard(need_header=False):
                        return
                    res = outer._dispatch({"op": "ping"})
                    res["bridge"] = 2
                    res["port"] = outer.port
                    self._send(200, res)
                    return
                if url.path == "/match":
                    if not self._guard():
                        return
                    host = (parse_qs(url.query).get("host") or [""])[0].strip().lower()
                    if not host or len(host) > MAX_HOST_LEN:
                        self._send(400, {"ok": False, "error": "bad_host_param"})
                        return
                    res = outer._dispatch({"op": "match", "host": host})
                    if not res.get("ok") and res.get("error") == "locked":
                        self._send(423, res)
                        return
                    self._send(200, res)
                    return
                self._send(404, {"ok": False, "error": "not_found"})

            def do_POST(self):                   # noqa: N802
                # 没有写接口；给个明确答复而不是挂住
                self._guard()
                self._send(405, {"ok": False, "error": "read_only"})

        return Handler


def make_http_bridge(vault, parent=None, quiet=True):
    """主程序里调用：起桥，失败返回 None（不影响主功能）。"""
    srv = HttpBridge(vault, parent=parent, quiet=quiet)
    try:
        port = srv.start()
    except OSError:
        return None
    srv.port = port
    return srv

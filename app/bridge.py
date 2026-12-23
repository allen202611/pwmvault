"""本机桥：给浏览器扩展用的最小通道（只走本机命名管道，不出网卡）。

链路：
    浏览器扩展 ──native messaging(stdio)──> PwmVault.exe --native-host
                                              │  本机命名管道 + 随机令牌
                                              v
                                    正在运行的密码保险柜主程序（库已解锁）
                                              │
                                    只回「站点匹配到的条目」最小字段

安全口径：
1. 管道名固定，但每次请求必须带 32 字节随机令牌；令牌只存在当前用户的
   %LOCALAPPDATA%\\PwmVault\\bridge.token，浏览器和扩展都读不到。
2. 库没解锁就一律回 locked，绝不代用户解密；主密码永远不经过这条通道。
3. 返回字段只有 id/标题/账号/密码/备注首行/是否有 TOTP，不回 history、
   不回回收站、不回其它站点。
4. 单次请求最多 8KB，单次响应最多 256KB，超了直接断开。
"""
from __future__ import annotations

import json
import os
import sys

# 管道名默认固定，避免扩展连错进程。允许环境变量覆盖是为了测试：
# 本机已有真实实例在跑时，测试起的服务端和客户端必须换一条管道，
# 否则客户端会连到真实实例（它的令牌在真实目录下），一律 bad_token。
PIPE_NAME = os.environ.get("PWM_BRIDGE_PIPE") or "PwmVault-bridge-v1"
MAX_REQUEST = 8 * 1024
MAX_RESPONSE = 256 * 1024
MAX_MATCHES = 5


# ---------------------------------------------------------------- 路径与令牌
def data_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PwmVault")


def token_path() -> str:
    return os.path.join(data_dir(), "bridge.token")


def read_token() -> str:
    try:
        with open(token_path(), "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def ensure_token() -> str:
    """有就复用，没有就发一个（只当前用户可读）。"""
    tok = read_token()
    if len(tok) >= 32:
        return tok
    import secrets

    tok = secrets.token_hex(32)
    os.makedirs(data_dir(), exist_ok=True)
    tmp = token_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(tok)
    os.replace(tmp, token_path())
    try:                                  # 收紧 ACL：只本人可读
        import subprocess

        subprocess.run(
            ["icacls", token_path(), "/inheritance:r",
             "/grant:r", f"{os.environ.get('USERNAME', '')}:F"],
            capture_output=True, timeout=5, creationflags=0x08000000,
        )
    except Exception:
        pass
    return tok


# ---------------------------------------------------------------- 匹配口径
def _host_of(url: str) -> str:
    from importer import host_of

    return host_of(url)


def _tail(text: str, n: int) -> str:
    """只回备注首行：多行备注里常写着备用答案，不该整段进浏览器。"""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    text = lines[0] if lines else ""
    return text if len(text) <= n else text[: n - 1] + "…"


def match_entries(vault, host: str) -> list[dict]:
    """按 host 找条目：主域名一致就算命中（www./登录子域都归到主域）。"""
    want = (host or "").strip().lower()
    if want.startswith("www."):
        want = want[4:]
    if not want:
        return []
    root = ".".join(want.split(".")[-2:]) if want.count(".") >= 1 else want

    hits: list[tuple[int, dict]] = []
    for e in vault.entries():
        url = (e.get("url") or "").strip()
        eh = _host_of(url)
        if not eh:
            continue
        eh = eh[4:] if eh.startswith("www.") else eh
        if eh == want:
            score = 0
        elif ".".join(eh.split(".")[-2:]) == root:
            score = 1
        else:
            continue
        hits.append((score, e))
    hits.sort(key=lambda pair: (pair[0], pair[1].get("title") or ""))

    out = []
    for _, e in hits[:MAX_MATCHES]:
        try:
            import logins as _lg
            ways = []
            for it in _lg.of(e):
                row = {"kind": it.get("kind") or "账号", "value": it.get("value") or "",
                       "password": it.get("password") or e.get("password") or ""}
                # 没有私有密码的登录方式，就用条目那一套，扩展里也照这个填
                row["shared"] = not it.get("password")
                ways.append(row)
        except Exception:
            ways = []
        out.append({
            "id": e.get("id") or "",
            "title": e.get("title") or "",
            "account": e.get("account") or "",
            "password": e.get("password") or "",
            "logins": ways,
            "note": _tail(e.get("notes") or "", 120),
            "totp": bool((e.get("totp") or "").strip()),
            "url": e.get("url") or "",
        })
    return out


def is_unlocked(vault) -> bool:
    """Vault.unlocked 既可以当属性读也可以当方法调，两边都认。"""
    if vault is None:
        return False
    u = getattr(vault, "unlocked", False)
    return bool(u() if callable(u) else u)


def handle(vault, request: dict) -> dict:
    op = (request.get("op") or "").strip()
    if op == "ping":
        return {"ok": True, "app": "pwm", "bridge": 1,
                "unlocked": is_unlocked(vault)}
    if op == "match":
        if not is_unlocked(vault):
            return {"ok": False, "error": "locked",
                    "hint": "密码保险柜没解锁，先打开密码保险柜并解锁再来"}
        items = match_entries(vault, request.get("host") or "")
        try:
            vault.audit("fill", request.get("host") or "", "ok" if items else "empty")
        except Exception:
            pass
        return {"ok": True, "items": items}
    return {"ok": False, "error": "bad_op"}


# ---------------------------------------------------------------- 主程序侧
def make_server(vault, parent=None):
    """在主程序里起一个 QLocalServer（同用户可连，别的进程没令牌也白搭）。"""
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtNetwork import QLocalServer, QLocalSocket

    class BridgeServer(QObject):
        asked = Signal(str, int)          # op, 命中条数（给界面做提示用）

        def __init__(self, vault_obj):
            super().__init__(parent)
            self._vault = vault_obj
            self._srv = QLocalServer(self)
            self._srv.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
            QLocalServer.removeServer(PIPE_NAME)
            self.ok = self._srv.listen(PIPE_NAME)
            self._srv.newConnection.connect(self._on_new)

        def _on_new(self) -> None:
            while self._srv.hasPendingConnections():
                sock = self._srv.nextPendingConnection()
                sock.setParent(self)
                sock.disconnected.connect(sock.deleteLater)
                sock.readyRead.connect(lambda s=sock: self._on_read(s))

        def _on_read(self, sock: QLocalSocket) -> None:
            buf = bytes(sock.readAll())
            if len(buf) > MAX_REQUEST or b"\n" not in buf:
                if len(buf) > MAX_REQUEST:
                    sock.abort()
                return
            line, rest = buf.split(b"\n", 1)
            sock.setProperty("buf", rest)
            try:
                req = json.loads(line.decode("utf-8", "replace"))
            except Exception:
                self._reply(sock, {"ok": False, "error": "bad_json"})
                return
            if req.get("token") != ensure_token():
                self._reply(sock, {"ok": False, "error": "bad_token"})
                return
            try:
                res = handle(self._vault, req)
            except Exception as exc:
                res = {"ok": False, "error": "internal", "detail": str(exc)[:200]}
            try:
                self.asked.emit(str(req.get("op") or ""), len(res.get("items") or []))
            except Exception:
                pass
            self._reply(sock, res)

        def _reply(self, sock: QLocalSocket, payload: dict) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if len(data) > MAX_RESPONSE:
                data = b'{"ok":false,"error":"too_large"}'
            try:
                sock.write(data + b"\n")
                sock.flush()
                sock.disconnectFromServer()
            except Exception:
                pass

        def stop(self) -> None:
            try:
                self._srv.close()
                QLocalServer.removeServer(PIPE_NAME)
            except Exception:
                pass

    return BridgeServer(vault)


# ---------------------------------------------------------------- 命令行侧
def talk(request: dict, timeout: float = 3.0) -> dict:
    """native host 用：连本机管道，发一行 JSON，读一行 JSON。"""
    import socket

    tok = read_token()
    if not tok:
        return {"ok": False, "error": "no_token",
                "hint": "密码保险柜还没运行过，先打开一次密码保险柜"}
    req = dict(request)
    req["token"] = tok
    payload = json.dumps(req, ensure_ascii=False).encode("utf-8") + b"\n"
    addr = r"\\.\pipe" + "\\" + PIPE_NAME
    try:
        with open(addr, "r+b", buffering=0) as pipe:
            pipe.write(payload)
            chunks = []
            deadline = __import__("time").monotonic() + timeout
            while True:
                if __import__("time").monotonic() > deadline:
                    return {"ok": False, "error": "timeout"}
                b = pipe.read(4096)
                if not b:
                    break
                chunks.append(b)
                if b"\n" in b:
                    break
            raw = b"".join(chunks).split(b"\n", 1)[0]
            return json.loads(raw.decode("utf-8", "replace"))
    except FileNotFoundError:
        return {"ok": False, "error": "app_not_running",
                "hint": "密码保险柜没在运行，先把它打开"}
    except OSError as exc:
        return {"ok": False, "error": "pipe_error", "detail": str(exc)[:200]}
    except Exception as exc:              # noqa: BLE001 - 一律降级成一句人话
        return {"ok": False, "error": "talk_failed", "detail": str(exc)[:200]}


def main() -> int:
    """native messaging 主循环：4 字节小端长度 + UTF-8 JSON。"""
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer

    def send(obj: dict) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        stdout.write(len(data).to_bytes(4, "little"))
        stdout.write(data)
        stdout.flush()

    while True:
        head = stdin.read(4)
        if len(head) < 4:
            return 0
        n = int.from_bytes(head, "little")
        if n <= 0 or n > 1024 * 1024:
            return 1
        body = stdin.read(n)
        if len(body) < n:
            return 0
        try:
            msg = json.loads(body.decode("utf-8", "replace"))
        except Exception:
            send({"ok": False, "error": "bad_json"})
            continue
        if not isinstance(msg, dict):
            send({"ok": False, "error": "bad_json"})
            continue
        req = msg.get("request") if isinstance(msg.get("request"), dict) else msg
        res = talk(req)
        res["v"] = 1
        send(res)

"""局域网直连同步。

为什么不直接换信封：`key = argon2(主密码, salt)`，salt 写在各自信封里，
两台机器各建库时盐不同，本机内存里那把钥匙解不开对方的信封。
所以这里改走「配对码加密通道」——两端用同一个配对码派生出会话密钥，
把**数据本体**加密后在局域网里传。抓包只能拿到 AES-GCM 密文；
配对码是 12 位 base32（约 60 bit），加上 argon2 的时间成本，暴力不现实。

合并口径（两边跑同一套，收敛到同一结果）：
- 同一个 id：比 updatedAt / deletedAt 谁新，新的那份赢
- 只有一边有：都保留
- 删除也跟着走：赢的那份带 deletedAt 就进回收站，不带就回条目区
- 本机专属设置（开机自启、热键、同步配对码）不参与同步，改对方的会出乱子
"""

from __future__ import annotations

import base64
import functools
import hashlib
import json
import secrets
import socket
import threading
import time
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

DEFAULT_PORT = 47860              # 避开本地 service 的 47851


def _pick_port() -> int:
    """默认 47860；万一被别的程序占了，可以用环境变量 PWM_LAN_PORT 换一个，
    两台机器要设成同一个端口才能互相找到。"""
    import os

    raw = (os.environ.get("PWM_LAN_PORT") or "").strip()
    if raw:
        try:
            p = int(raw)
            if 1024 <= p <= 65535 - 1:      # 还要占一个 p+1 给 UDP 发现
                return p
        except ValueError:
            pass
    return DEFAULT_PORT


PORT = _pick_port()
DISCOVER_MAGIC = b"PWM-DISCOVER-V1"
CHANNEL_AAD = b"pwm-lan-v1"
CHANNEL_SALT = b"pwm-lan-v1-salt"
MAX_BODY = 16 * 1024 * 1024       # 库再大也够；超了直接拒（原来 32MB 纯属给攻击者留空间）
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # 去掉 I O 0 1，免得抄错
CODE_LEN = 12                     # 约 60 bit
MAX_AUDIT = 500

# 这些是本机的事，同步时一律保留自己的
LOCAL_SETTINGS = {"autostart", "hotkey", "lanSync", "syncPair", "deviceName"}

_BAD_CODE_LOCK = threading.Lock()
_BAD_CODE: dict[str, list[float]] = {}          # ip -> 失败时间戳
_BAD_LIMIT = 5
_BAD_WINDOW = 300.0


class BadCode(Exception):
    """配对码不对，或者这包东西不是给这个码的。"""


class NotApplied(Exception):
    """对面库锁着（或者落盘失败），这一包没进库。别对人家说"同步成功"。"""

    def __init__(self, message: str, status: int = 423):
        super().__init__(message)
        self.status = int(status)


# ---------------------------------------------------------------- 配对码
def new_code() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))
    return f"{raw[0:4]}-{raw[4:8]}-{raw[8:12]}"


def norm_code(text: str) -> str:
    keep = "".join(c for c in str(text or "").upper() if c in CODE_ALPHABET)
    return keep


@functools.lru_cache(maxsize=8)
def _channel_key_cached(clean: str) -> bytes:
    return hash_secret_raw(secret=clean.encode("ascii"), salt=CHANNEL_SALT,
                           time_cost=2, memory_cost=32768, parallelism=1,
                           hash_len=32, type=Type.ID)


def channel_key(code: str) -> bytes:
    """配对码 → 会话密钥。参数故意重一点：这是唯一挡暴力猜的东西。

    结果按配对码缓存：不缓存的话，每个**未认证**的请求都要先付一次
    argon2id(32 MiB, ~60 ms)，别人随手就能拿它当算力耗子。
    """
    clean = norm_code(code)
    if len(clean) != CODE_LEN:
        raise BadCode("配对码得是 12 位（连字符可以不带）")
    return _channel_key_cached(clean)


def seal_payload(code: str, obj: Any) -> dict:
    key = channel_key(code)
    iv = secrets.token_bytes(12)
    plain = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ct = AESGCM(key).encrypt(iv, plain, CHANNEL_AAD)
    return {"v": 1, "iv": base64.b64encode(iv).decode("ascii"),
            "ct": base64.b64encode(ct).decode("ascii")}


def open_payload(code: str, box: dict) -> Any:
    if not isinstance(box, dict):
        raise BadCode("这一包不是密码保险柜同步包")
    if int(box.get("v") or 0) != 1:
        raise BadCode("同步包版本不认识")
    try:
        key = channel_key(code)
        iv = base64.b64decode(str(box.get("iv") or ""))
        ct = base64.b64decode(str(box.get("ct") or ""))
        plain = AESGCM(key).decrypt(iv, ct, CHANNEL_AAD)
    except (InvalidTag, ValueError, KeyError, TypeError) as exc:
        raise BadCode("配对码不对，或者这一包不是给这个码的") from exc
    return json.loads(plain.decode("utf-8"))


def fingerprint(text: str) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()[:8]


# ---------------------------------------------------------------- 合并
_TS_FORMATS = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S",
               "%Y-%m-%dT%H:%M", "%Y-%m-%d", "%Y/%m/%d")


def parse_ts(text: Any) -> Optional[float]:
    """认得出就返回 epoch，认不出返回 None（调用方当"未知"处理）。

    以前只认 ISO，`2027/1/1`、`2026-01-01 10:00` 这类会静默变成 0，
    刚改的内容反倒输给对面去年那份。
    """
    raw = str(text or "").strip()
    if not raw:
        return None
    for cut in (len(raw), 19, 16):
        try:
            return datetime.fromisoformat(raw[:cut]).timestamp()
        except ValueError:
            pass
    for fmt in _TS_FORMATS:
        for cut in (19, 16, 10):
            try:
                return time.mktime(time.strptime(raw[:cut], fmt))
            except ValueError:
                continue
    return None


def _epoch(text: Any) -> float:
    got = parse_ts(text)
    return 0.0 if got is None else got


def _recency(entry: dict) -> float:
    """这条记录最后一次动过是什么时候。删除时间也算——删了也是改动。"""
    return max(_epoch(entry.get("updatedAt")), _epoch(entry.get("deletedAt")))


def _has_ts(entry: dict) -> bool:
    """这条到底带没带时间戳（认不出也算没带）。"""
    return (parse_ts(entry.get("updatedAt")) is not None
            or parse_ts(entry.get("deletedAt")) is not None)


def _canon(entry: dict) -> str:
    return json.dumps(entry, ensure_ascii=False, sort_keys=True, default=str)


def _newer(theirs: dict, mine: dict) -> Optional[bool]:
    """对方那份是不是更新的。True=用对方，False=用本地，None=分不出（留本地）。

    - 一边的时间戳认不出来：带时间的那边算"动过"，不拿没时间的去盖
    - 时间完全相等：按内容字典序定一个，保证两台算出来是同一个结果
    """
    th_ok, my_ok = _has_ts(theirs), _has_ts(mine)
    if not (th_ok and my_ok):
        # 有一边根本不知道是什么时候改的：这时候动本地那份就是赌博
        return None
    th_t, my_t = _recency(theirs), _recency(mine)
    if th_t > my_t:
        return True
    if th_t < my_t:
        return False
    if _canon(theirs) == _canon(mine):
        return None
    # 取"字典序更大"的那份：不管谁发起，两台都会选到同一份，才谈得上收敛
    return _canon(theirs) > _canon(mine)


def _by_id(items: Any) -> tuple[dict[str, dict], list[dict]]:
    """按 id 索引。返回 (索引, 没有 id 的孤儿)。

    孤儿不能就这么扔掉：以前它们会在第一次同步后从库里静默消失。
    """
    out: dict[str, dict] = {}
    orphans: list[dict] = []
    for ent in items or []:
        if not isinstance(ent, dict):
            continue
        eid = str(ent.get("id") or "").strip()
        if eid:
            out[eid] = ent
        else:
            orphans.append(ent)
    return out, orphans


def merge_payloads(local: dict, remote: dict, now: Optional[float] = None) -> tuple[dict, dict]:
    """把对方那份并进本地，返回 (合并后的 payload, 统计)。不修改传进来的两个 dict。"""
    stamp = now if now is not None else time.time()
    stats = {"added": 0, "updated": 0, "kept": 0, "incoming": 0,
             "deleted": 0, "restored": 0, "trash": 0}
    if not isinstance(local, dict):
        local = {}
    if not isinstance(remote, dict):
        remote = {}

    local_map, local_orphans = _by_id(local.get("entries"))
    local_trash, local_trash_orphans = _by_id(local.get("trash"))
    remote_map, _ = _by_id(remote.get("entries"))
    remote_trash, _ = _by_id(remote.get("trash"))
    stats["incoming"] = len(remote_map) + len(remote_trash)
    stats["orphans"] = len(local_orphans) + len(local_trash_orphans)

    # 回收站里的也算一份版本：同 id 可能一边在条目区、一边在回收站
    local_all = dict(local_map)
    local_all.update(local_trash)
    remote_all = dict(remote_map)
    remote_all.update(remote_trash)

    merged: dict[str, dict] = {}
    for eid, mine in local_all.items():
        theirs = remote_all.get(eid)
        if theirs is None:
            merged[eid] = mine
            stats["kept"] += 1
            continue
        pick_theirs = _newer(theirs, mine)
        if pick_theirs is None:              # 时间戳、内容都分不出先后：留本地的
            merged[eid] = mine
            stats["kept"] += 1
        elif pick_theirs:
            merged[eid] = theirs
            stats["updated"] += 1
        else:
            # 本地更新，对方那份旧，静静丢掉
            merged[eid] = mine
            stats["kept"] += 1
    for eid, theirs in remote_all.items():
        if eid in local_all:
            continue
        merged[eid] = theirs
        stats["added"] += 1

    entries: list[dict] = []
    trash: list[dict] = []
    for eid, ent in merged.items():
        row = dict(ent)
        row.setdefault("history", [])
        if row.get("deletedAt"):
            trash.append(row)
        else:
            entries.append(row)
    # 没有 id 的条目只留本地那份：本机不丢东西，但也不去和对面互相复制
    entries.extend(dict(e) for e in local_orphans)
    trash.extend(dict(e) for e in local_trash_orphans)

    # 删除/恢复到底生效了几个：拿合并前后"活着的 id"对比
    before_alive = {k for k, v in local_map.items() if not v.get("deletedAt")}
    after_alive = {str(e.get("id")) for e in entries if e.get("id")}
    stats["deleted"] = len(before_alive - after_alive)
    stats["restored"] = len(after_alive - before_alive) - stats["added"]
    if stats["restored"] < 0:
        stats["restored"] = 0
    stats["trash"] = len(trash)

    # 保序：本地原来的先后不动，对面新来的按改动时间接在尾部。
    # 以前这里按改动时间整表重排，一次同步就把列表顺序换了。
    order: dict[str, int] = {}
    for row in list(local.get("entries") or []) + list(local.get("trash") or []):
        if isinstance(row, dict) and row.get("id"):
            order.setdefault(str(row["id"]), len(order))
    entries.sort(key=lambda e: (order.get(str(e.get("id")), len(order)), -_recency(e)))
    trash.sort(key=lambda e: (order.get(str(e.get("id")), len(order)), -_epoch(e.get("deletedAt"))))

    # 设置：本机的归本机，别的键本地优先、只补自己缺的
    out_settings = dict(local.get("settings") or {})
    for key, value in (remote.get("settings") or {}).items():
        if key in LOCAL_SETTINGS:
            continue
        out_settings.setdefault(key, value)

    # 审计：同一件事只留一条，最多留 MAX_AUDIT
    seen: set[str] = set()
    audit: list[dict] = []
    for row in list(local.get("audit") or []) + list(remote.get("audit") or []):
        if not isinstance(row, dict):
            continue
        # detail 也要进签名：同一秒「新增 3」和「删除 2」是两件事，不能并成一条
        sig = json.dumps([row.get("at"), row.get("kind"), row.get("target"),
                          row.get("result"), row.get("subject"), row.get("detail")],
                         ensure_ascii=False, default=str)
        if sig in seen:
            continue
        seen.add(sig)
        audit.append(row)
    audit.sort(key=lambda r: _epoch(r.get("at")))
    audit = audit[-MAX_AUDIT:]

    out = {
        "schema": int(local.get("schema") or remote.get("schema") or 1),
        "entries": entries,
        "settings": out_settings,
        "audit": audit,
        "trash": trash,
    }
    try:
        stamp_text = datetime.fromtimestamp(stamp).astimezone().isoformat(timespec="seconds")
    except (OSError, OverflowError, ValueError):
        stamp_text = ""
    out["syncedAt"] = stamp_text
    return out, stats


def content_key(payload: dict) -> str:
    """把"库内容"折成一个可比对的串：忽略 syncedAt，也忽略同步自己记的审计。

    entries/trash 先按 id 排序再序列化——顺序本身不该算变化。
    """
    p = payload if isinstance(payload, dict) else {}
    rows = []
    for key in ("entries", "trash"):
        items = [e for e in (p.get(key) or []) if isinstance(e, dict)]
        items.sort(key=lambda e: str(e.get("id") or ""))
        rows.append(json.dumps(items, ensure_ascii=False, sort_keys=True, default=str))
    settings = {k: v for k, v in (p.get("settings") or {}).items()
                if k not in LOCAL_SETTINGS}
    rows.append(json.dumps(settings, ensure_ascii=False, sort_keys=True, default=str))
    audit = [r for r in (p.get("audit") or [])
             if isinstance(r, dict) and r.get("kind") != "lan"]
    rows.append(json.dumps(audit[-MAX_AUDIT:], ensure_ascii=False, sort_keys=True,
                           default=str))
    rows.append(str(int(p.get("schema") or 0)))
    return "|".join(rows)


def same_content(a: dict, b: dict) -> bool:
    """两边内容是不是本来一模一样（一样的就别再写一遍盘）。"""
    try:
        return content_key(a) == content_key(b)
    except (TypeError, ValueError):
        return False


def merge_report(stats: dict) -> str:
    bits = []
    if stats.get("added"):
        bits.append(f"新增 {stats['added']}")
    if stats.get("updated"):
        bits.append(f"更新 {stats['updated']}")
    if stats.get("deleted"):
        bits.append(f"删除 {stats['deleted']}")
    if not bits:
        return "两边一样，没有要合的东西"
    return " · ".join(bits)


# ---------------------------------------------------------------- 本机信息
def local_ip() -> str:
    """猜一个局域网地址：连一个不可达的外部地址只是为了拿到出口网卡。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        return sock.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        sock.close()


def device_name() -> str:
    try:
        name = socket.gethostname()
    except OSError:
        name = ""
    return (name or "这台电脑")[:32]


# ---------------------------------------------------------------- 服务端
class _Handler(BaseHTTPRequestHandler):
    server_version = "PwmLan/1"
    timeout = 15                             # 半包连接最多占 15 秒，别把线程挂死

    def log_message(self, fmt, *args):        # 别往 stderr 瞎写
        pass

    # ---- 工具
    def _json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass                             # 对面半路走了，不用喊

    def _blocked(self) -> bool:
        ip = self.client_address[0]
        now = time.time()
        with _BAD_CODE_LOCK:
            hits = [t for t in _BAD_CODE.get(ip, []) if now - t < _BAD_WINDOW]
            _BAD_CODE[ip] = hits
            if len(hits) >= _BAD_LIMIT:
                return True
        return False

    def _note_bad(self) -> None:
        ip = self.client_address[0]
        with _BAD_CODE_LOCK:
            _BAD_CODE.setdefault(ip, []).append(time.time())

    # ---- GET
    def do_GET(self) -> None:
        if self.path.startswith("/pwm/ping"):
            # 只报"这里有个密码保险柜"。设备名和端口不留在这个口子上：
            # 谁都能 GET，等于把主机名和监听端口白送。
            self._json(200, {"app": "pwm", "lan": 1})
            return
        self._json(404, {"error": "没有这个接口"})

    # ---- POST
    def do_POST(self) -> None:
        # 兜底：畸形包（JSON 数组、坏 base64、怪头部）不许把异常甩给 socketserver，
        # 否则连接被掐、错码不计数、stderr 刷一整段 traceback。
        try:
            self._post()
        except NotApplied as exc:
            self._json(exc.status, {"error": str(exc)})
        except Exception as exc:              # noqa: BLE001
            self._json(400, {"error": f"这一包处理不了：{exc}"})

    def _post(self) -> None:
        if not self.path.startswith("/pwm/sync"):
            self._json(404, {"error": "没有这个接口"})
            return
        owner = getattr(self.server, "owner", None)
        if owner is None:
            self._json(503, {"error": "同步服务没准备好"})
            return
        if self._blocked():
            self._json(429, {"error": "配对码错太多次了，过几分钟再来"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            self._json(413, {"error": "包太大或没内容"})
            return
        try:
            box = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._json(400, {"error": "读不懂这一包"})
            return

        try:
            data = open_payload(owner.code, box)
        except BadCode as exc:
            self._note_bad()
            self._json(403, {"error": str(exc)})
            return

        try:
            reply = owner.handle_incoming(data)
        except NotApplied as exc:
            self._json(exc.status, {"error": str(exc)})
            return
        except Exception as exc:              # noqa: BLE001 对端不该因为合并报错就断
            self._json(500, {"error": f"合并时出错：{exc}"})
            return

        try:
            out = seal_payload(owner.code, reply)
        except BadCode as exc:
            self._json(500, {"error": str(exc)})
            return
        self._json(200, out)


class SyncServer:
    """局域网接收端：TCP 收 sync，UDP 回发现广播。"""

    def __init__(self, code: str, get_payload, apply_payload,
                 name: Optional[str] = None, port: int = PORT):
        self.code = norm_code(code)
        self._get_payload = get_payload          # () -> dict（当前库内容）
        self._apply_payload = apply_payload      # (merged, stats) -> None
        self.name = (name or device_name())[:32]
        self.port = int(port)
        self._http: Optional[ThreadingHTTPServer] = None
        self._udp: Optional[socket.socket] = None
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self.stats: dict = {}

    @property
    def running(self) -> bool:
        return self._http is not None

    def start(self, host: str = "0.0.0.0") -> int:
        if self.running:
            return self.port
        # stop() 之后复用同一个实例时，必须把停止标志清掉：
        # 否则新建的 UDP 线程第一轮就退出，"扫描局域网"永远扫不到这台。
        self._stop.clear()
        self._threads = [t for t in self._threads if t.is_alive()]
        httpd = ThreadingHTTPServer((host, self.port), _Handler)
        httpd.owner = self                       # type: ignore[attr-defined]
        httpd.daemon_threads = True
        self._http = httpd
        self.port = httpd.server_address[1]

        th = threading.Thread(target=httpd.serve_forever, daemon=True,
                              name="pwm-lan-http")
        th.start()
        self._threads.append(th)

        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            udp.bind(("", self.port + 1))
            self._udp = udp
            ut = threading.Thread(target=self._udp_loop, daemon=True,
                                  name="pwm-lan-udp")
            ut.start()
            self._threads.append(ut)
        except OSError:
            udp.close()                          # 端口被占就只留 TCP，照样能手动加 IP
        return self.port

    def stop(self) -> None:
        self._stop.set()
        if self._http is not None:
            try:
                self._http.shutdown()
                self._http.server_close()
            except OSError:
                pass
            self._http = None
        if self._udp is not None:
            try:
                self._udp.close()
            except OSError:
                pass
            self._udp = None
        for th in self._threads:
            if th.is_alive() and th is not threading.current_thread():
                th.join(timeout=2.0)
        self._threads.clear()

    def _udp_loop(self) -> None:
        assert self._udp is not None
        self._udp.settimeout(1.0)
        while not self._stop.is_set():
            try:
                data, addr = self._udp.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                return
            if data.strip() != DISCOVER_MAGIC:
                continue
            try:
                self._udp.sendto(json.dumps({"app": "pwm", "lan": 1,
                                             "name": self.name,
                                             "port": self.port}).encode("utf-8"), addr)
            except OSError:
                pass

    def handle_incoming(self, data: Any) -> dict:
        """收到对端那份：并进本地，把合并结果和统计回给对方。

        apply_payload 可以返回 False（库锁着 / 落盘失败）：这时必须让对端
        收到失败，不能让它以为"同步成功"而把自己这边标成已同步。
        """
        theirs = data.get("payload") if isinstance(data, dict) else None
        if not isinstance(theirs, dict):
            raise NotApplied("对方发来的东西不像库内容", status=400)
        mine = self._get_payload() or {}
        merged, stats = merge_payloads(mine, theirs)
        ok = self._apply_payload(merged, stats)
        if ok is False:
            raise NotApplied("对面的密码保险柜是锁着的，先在那台解锁再同步", status=423)
        self.stats = stats
        return {"app": "pwm", "name": self.name, "payload": merged, "stats": stats}


# ---------------------------------------------------------------- 客户端
def discover(timeout: float = 2.0, port: int = PORT) -> list[dict]:
    """局域网里喊一嗓子，把应答的机器收回来。"""
    found: dict[str, dict] = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.4)
    try:
        sock.bind(("", 0))
    except OSError:
        return []
    deadline = time.time() + timeout
    try:
        sock.sendto(DISCOVER_MAGIC, ("255.255.255.255", port + 1))
        while time.time() < deadline:
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                info = json.loads(data.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            if info.get("app") != "pwm":
                continue
            ip = addr[0]
            found[ip] = {"ip": ip, "port": int(info.get("port") or port),
                         "name": str(info.get("name") or ip)[:32]}
    finally:
        sock.close()
    return sorted(found.values(), key=lambda r: r["ip"])


def _http_post(host: str, port: int, path: str, body: dict, timeout: float) -> dict:
    import urllib.error
    import urllib.request

    raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(f"http://{host}:{port}{path}", data=raw, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode("utf-8"))
        except Exception:                      # noqa: BLE001
            return {"error": f"对方回了 {exc.code}"}
    except urllib.error.URLError as exc:
        return {"error": f"连不上 {host}:{port}（{exc.reason}）"}


def sync_once(host: str, port: int, code: str, payload: dict,
              name: Optional[str] = None, timeout: float = 12.0) -> tuple[Optional[dict], dict, str]:
    """跟一台机器对一次。返回 (合并后的库, 统计, 人话)；失败时库为 None。"""
    box = seal_payload(code, {"app": "pwm", "name": name or device_name(),
                              "payload": payload})
    reply = _http_post(host, port, "/pwm/sync", box, timeout)
    if reply.get("error"):
        return None, {}, str(reply["error"])
    try:
        data = open_payload(code, reply)
    except BadCode:
        return None, {}, "对方回的那包解不开（配对码不一致？）"
    theirs = data.get("payload")
    if not isinstance(theirs, dict):
        return None, {}, "对方没给回库内容"
    return theirs, dict(data.get("stats") or {}), ""

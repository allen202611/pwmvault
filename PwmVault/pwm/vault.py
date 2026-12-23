"""密码库：一个加密文件，解锁后整库在内存里，锁上就清空。

- 每次保存换新 IV；保存前把上一版写成 .bak
- 明文只存在于解锁后的进程内存，任何接口都不返回密码
- 自动锁定：闲置超时（默认 5 分钟）
"""
from __future__ import annotations

import glob
import json
import os
import secrets
import shutil
import socket
import threading
import time
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from typing import Optional

from . import format as fmt
from .audit import fingerprint
from .format import BadEnvelope, BadPassword

SCHEMA = 1
MAX_AUDIT = 500
MAX_HISTORY = 5      # 每条留最近 5 个旧密码，够找回，不撑爆库
ROLLING_KEEP = 10   # 滚动备份留最近 10 次保存
DAILY_KEEP = 30      # 按天留 30 份：改得勤时滚动备份只有几分钟历史，靠它找回昨天
WEEKLY_KEEP = 8      # 按周留 8 份
TRASH_DAYS = 30      # 回收站里的东西放这么久自动清掉
TOMBSTONE_DAYS = 180  # 清掉之后只留一块瘦身墓碑，再留半年才物理删


def tombstone(entry: dict) -> dict:
    """把一条回收站条目"焚毁"成墓碑：只留 id / 标题 / 删除时间，敏感内容清空。

    同步的删除语义靠"回收站里那条"承载（对面按 id 判本地没有就新增）。
    物理删掉它，离线那台一上线就会把删掉的东西整条推回来，所以彻底删
    改成焚毁：界面不再显示，合并时照样算一次删除。
    """
    out = {"id": entry.get("id"),
           "title": entry.get("title") or "",
           "deletedAt": entry.get("deletedAt") or fmt.now_iso(),
           "purged": True,
           "purgedAt": fmt.now_iso()}
    if entry.get("site"):
        out["site"] = entry.get("site")
    return out


def empty_payload() -> dict:
    return {
        "schema": SCHEMA,
        "entries": [],
        "settings": {
            "autolockMinutes": 5,
            "clipboardSeconds": 30,
            "revealSeconds": 30,
            "quietHours": ["23:30", "07:00"],
        },
        "audit": [],
        "trash": [],
    }


def _deleted_epoch(entry: dict) -> float:
    """回收站条目的删除时间。时间戳乱的当"刚删"，宁可留着也不误删。"""
    raw = str(entry.get("deletedAt") or "").strip()
    if not raw:
        return time.time()
    for pattern, cut in (("%Y-%m-%dT%H:%M:%S", 19), ("%Y-%m-%d %H:%M:%S", 19),
                         ("%Y-%m-%d", 10)):
        try:
            return time.mktime(time.strptime(raw[:cut], pattern))
        except ValueError:
            continue
    return time.time()


class Vault:
    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        self.env: Optional[dict] = None          # 磁盘上的信封（密文）
        self.key: Optional[bytes] = None          # 解锁后留在内存的派生密钥
        self.data: Optional[dict] = None          # 明文结构，锁定时置 None
        self._last_touch = 0.0
        self._disk_sig = None                     # 上次读到的 (版本, 大小, 时间)，用来发现别的设备动过
        # 局域网接收跑在 HTTP 线程上，界面也在存盘，两边共用一个 Vault。
        # 所有会碰 data/磁盘的入口都走这把可重入锁（audit/upsert 内部还会再 save）。
        self._lock = threading.RLock()
        # 落盘后挂的镜像通道（巧手/Mindreach 读的那份拷贝）；后端不认识它的类型，
        # 由 app 层 attach。镜像失败绝不影响主保存。
        self.mirror = None

    def attach_mirror(self, obj) -> None:
        """挂上落盘后的镜像通道；传 None 摘掉。"""
        self.mirror = obj

    def _mirror_after_save(self) -> None:
        """主库落盘成功后回镜像通道；任何异常都吞掉，不挡保存。"""
        if self.mirror is None:
            return
        try:
            self.mirror.mirror(self)
        except Exception:
            pass

    def _ensure_vault_id(self) -> str:
        """库内 data["vaultId"] 为准：缺失就生成，随下次保存写进信封顶层。"""
        assert self.data is not None
        vid = str(self.data.get("vaultId") or "").strip()
        if not vid:
            vid = fmt.new_vault_id()
            self.data["vaultId"] = vid
        return vid

    # ---------- 存放 ----------

    @property
    def backup_dir(self) -> str:
        return os.path.join(os.path.dirname(self.path), "backups")

    @property
    def meta_path(self) -> str:
        return self.path + ".meta.json"

    def _read_meta(self) -> dict:
        try:
            with open(self.meta_path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def _write_meta(self, meta: dict) -> None:
        # 临时名唯一：并发写同一个 .tmp 会把版本号算丢（实测 240 次并发只剩 55）
        tmp = f"{self.meta_path}.{os.getpid()}-{uuid.uuid4().hex[:8]}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(meta, fh, ensure_ascii=False)
            os.replace(tmp, self.meta_path)
        finally:
            try:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            except OSError:
                pass

    def _signature(self) -> dict:
        try:
            st = os.stat(self.path)
        except OSError:
            return {}
        meta = self._read_meta()
        return {"version": meta.get("version"), "size": st.st_size,
                "mtime": int(st.st_mtime)}

    def _prune(self, folder: str, keep: int) -> None:
        """删掉 folder 里除最近 keep 份之外的旧备份；单个删不掉不挡保存。"""
        olds = sorted(glob.glob(os.path.join(folder, "vault-*.pvault")))
        for extra in olds[:-keep]:
            try:
                os.remove(extra)
            except OSError:
                pass

    def _rolling_backup(self) -> None:
        """滚动备份：留最近 10 份，多余的删掉。"""
        if not os.path.exists(self.path):
            return
        os.makedirs(self.backup_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = os.path.join(self.backup_dir, f"vault-{stamp}.pvault")
        n = 1
        while os.path.exists(target):
            target = os.path.join(self.backup_dir, f"vault-{stamp}-{n}.pvault")
            n += 1
        shutil.copy2(self.path, target)
        self._prune(self.backup_dir, ROLLING_KEEP)

    @property
    def snapshot_dirs(self) -> dict:
        base = self.backup_dir
        return {"daily": os.path.join(base, "daily"),
                "weekly": os.path.join(base, "weekly")}

    def _tiered_backup(self) -> None:
        """按天 / 按周各留一份。

        滚动备份只包住最近 10 次保存：一天改十几次，历史就只剩几十分钟。
        这里在"当天第一次保存前"落一份（也就是昨天收工时的样子），
        同一周再落一份，出问题时能往回找得远一些。
        只在目标不存在时复制，一天最多多一次 IO。
        """
        if not os.path.exists(self.path):
            return
        plans = (("daily", time.strftime("%Y%m%d"), DAILY_KEEP),
                 ("weekly", time.strftime("%Y-W%W"), WEEKLY_KEEP))
        for tier, tag, keep in plans:
            folder = self.snapshot_dirs[tier]
            target = os.path.join(folder, f"vault-{tag}.pvault")
            if os.path.exists(target):
                continue
            try:
                os.makedirs(folder, exist_ok=True)
                shutil.copy2(self.path, target + ".tmp")
                os.replace(target + ".tmp", target)
                self._prune(folder, keep)
            except OSError:
                pass                     # 备份失败不能挡着正常的保存

    def snapshots(self) -> list[dict]:
        """所有备份，新的在前。tier：rolling（最近 10 次保存）/ daily / weekly。"""
        out = []
        spots = [("rolling", self.backup_dir)] + list(self.snapshot_dirs.items())
        for tier, folder in spots:
            for path in glob.glob(os.path.join(folder, "vault-*.pvault")):
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                out.append({"tier": tier, "path": path,
                            "name": os.path.basename(path),
                            "size": st.st_size, "mtime": st.st_mtime})
        out.sort(key=lambda r: r["mtime"], reverse=True)
        return out

    def restore_from(self, path: str, master: Optional[str] = None) -> tuple[bool, str]:
        """把某份备份恢复成当前库。返回 (成功, 人话)。

        先用内存里的密钥试解（大多数情况免密码）；解不开说明那份是改主密码之前的，
        这时要传当时的主密码。恢复前一定先把现在这份另存，别把仅有的好数据盖掉。
        """
        with self._lock:
            return self._restore_from_locked(path, master)

    def _restore_from_locked(self, path: str, master: Optional[str] = None) -> tuple[bool, str]:
        if not self.unlocked:
            return False, "先解锁再恢复"
        if not os.path.exists(path):
            return False, "这份备份不在了"
        try:
            env = fmt.read_file(path)
        except (OSError, ValueError) as exc:
            return False, f"这份备份读不出来：{exc}"
        if env.get("app") != fmt.APP:
            return False, "这不是密码本备份"

        payload, key = None, None
        if self.key is not None:                    # 先试现在这把钥匙
            try:
                payload, key = fmt.open_with_key(self.key, env), self.key
            except Exception:
                payload, key = None, None
        if payload is None:
            if not master:
                return False, "这份备份是用别的主密码存的，需要输入当时的主密码"
            try:
                payload, key = fmt.open_envelope(master, env)
            except (BadPassword, BadEnvelope):
                return False, "主密码不对，这份备份打不开"
        if not isinstance(payload, dict) or not isinstance(payload.get("entries"), list):
            return False, "这份备份的内容不完整，不敢用"

        # 先保住现在这份：万一恢复错了还能回来
        keep = None
        if self.exists:
            try:
                os.makedirs(self.backup_dir, exist_ok=True)
                keep = os.path.join(self.backup_dir,
                                    f"vault-恢复前-{time.strftime('%Y%m%d-%H%M%S')}.pvault")
                shutil.copy2(self.path, keep)
            except OSError:
                return False, "没法先备份当前库，为了安全先停下"

        payload.setdefault("entries", [])
        payload.setdefault("settings", empty_payload()["settings"])
        payload.setdefault("audit", [])
        payload.setdefault("trash", [])
        fmt.write_file_atomic(self.path, env)
        st = os.stat(self.path)
        version = int(self._read_meta().get("version") or 0) + 1
        self._write_meta({"version": version, "savedAt": env.get("savedAt"),
                          "size": st.st_size, "host": socket.gethostname(),
                          "mtime": int(st.st_mtime)})
        self.env, self.key, self.data = env, key, payload
        self._disk_sig = self._signature()
        self.touch()
        rows = len([e for e in payload["entries"] if not e.get("deletedAt")])
        tail = "（当前那份已另存为 恢复前 备份）" if keep else ""
        return True, f"已恢复：{rows} 条{tail}"

    def purge_trash(self, days: int = TRASH_DAYS) -> int:
        """回收站里放超过 days 天的清掉，返回清了几条。

        "清掉"= 焚毁成墓碑（见 tombstone）而不是物理删，否则局域网里
        离线过的那台一上线就会把删掉的条目整条推回来。墓碑自己再放
        TOMBSTONE_DAYS 天才真的物理删。
        """
        if not self.unlocked:
            return 0
        with self._lock:
            assert self.data is not None
            trash = self.data.get("trash") or []
            if not trash:
                return 0
            now = time.time()
            deadline = now - days * 86400
            tomb_deadline = now - TOMBSTONE_DAYS * 86400
            keep, burned, gone = [], [], 0
            for ent in trash:
                if not isinstance(ent, dict):
                    continue
                if ent.get("purged"):
                    if _deleted_epoch(ent) < tomb_deadline:
                        gone += 1          # 墓碑也过期了，物理删
                    else:
                        keep.append(ent)
                elif _deleted_epoch(ent) < deadline:
                    burned.append(tombstone(ent))
                    gone += 1
                else:
                    keep.append(ent)
            if not gone:
                return 0
            old = self.data["trash"]
            self.data["trash"] = keep + burned
            try:
                self.save()                # 自己落盘，不靠 audit 顺带
            except Exception:
                self.data["trash"] = old   # 落不下去就整笔回滚，别嘴上说清了
                raise
            self.audit("trash_purge", target=str(gone),
                       detail=f"回收站里超过 {days} 天的 {gone} 条自动清掉")
            return gone

    def external_change(self) -> bool:
        """磁盘上的库和本进程读到的不是同一份了（别的设备改过 / 网盘同步下来一份新的）。"""
        if self._disk_sig is None:
            return False
        current = self._signature()
        if not current:
            return False
        return (current.get("version") != self._disk_sig.get("version")
                or current.get("size") != self._disk_sig.get("size")
                or current.get("mtime") != self._disk_sig.get("mtime"))

    def reload_disk(self) -> bool:
        """认磁盘那份：用当前内存里的密钥重解一次。解不开说明是别人用别的主密码存的。"""
        if self.key is None:
            return False
        env = fmt.read_file(self.path)
        try:
            plain = AESGCM(self.key).decrypt(fmt.b64d(env["iv"]), fmt.b64d(env["ct"]), fmt.AAD)
        except (InvalidTag, KeyError, ValueError):
            return False
        self.data = json.loads(plain.decode("utf-8"))
        self.env = env
        self._disk_sig = self._signature()
        self._last_touch = time.time()
        return True

    def park_conflict(self) -> Optional[str]:
        """发现冲突时先把磁盘那份留一份副本，绝不静默覆盖。"""
        if not os.path.exists(self.path):
            return None
        os.makedirs(self.backup_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        keep = os.path.join(os.path.dirname(self.path), f"vault-冲突副本-{stamp}.pvault")
        shutil.copy2(self.path, keep)
        return keep

    # ---------- 生命周期 ----------

    @property
    def exists(self) -> bool:
        return os.path.exists(self.path)

    @property
    def unlocked(self) -> bool:
        return self.data is not None and self.key is not None

    def create(self, master: str) -> None:
        if self.exists:
            raise FileExistsError(f"库已存在：{self.path}")
        payload = empty_payload()
        payload["vaultId"] = fmt.new_vault_id()
        env, key = fmt.seal(master, payload)
        env["vaultId"] = payload["vaultId"]
        fmt.write_file_atomic(self.path, env)
        st = os.stat(self.path)
        self._write_meta({"version": 1, "savedAt": env["savedAt"], "size": st.st_size,
                          "host": socket.gethostname(), "mtime": int(st.st_mtime)})
        self.env, self.key, self.data = env, key, payload
        self._disk_sig = self._signature()
        self.touch()
        self._mirror_after_save()

    def load(self) -> None:
        """读磁盘上的信封（不解密），供界面判断"有没有库 / 是不是锁定"。"""
        if not self.exists:
            raise FileNotFoundError(self.path)
        self.env = fmt.read_file(self.path)
        if self.env.get("app") != fmt.APP:
            raise BadEnvelope("不是密码本文件")
        self._disk_sig = self._signature()
        self._last_touch = time.time()

    def unlock(self, master: str) -> None:
        if self.env is None:
            self.load()
        payload, key = fmt.open_envelope(master, self.env)
        payload.setdefault("entries", [])
        payload.setdefault("settings", empty_payload()["settings"])
        payload.setdefault("audit", [])
        payload.setdefault("trash", [])
        self.data, self.key = payload, key
        self._ensure_vault_id()
        self.touch()

    # ---------- 库身份（库名 / 配色） ----------

    @property
    def profile(self) -> dict:
        if not self.unlocked:
            return {}
        return dict((self.data or {}).get("profile") or {})

    @property
    def display_name(self) -> str:
        return str(self.profile.get("name") or "").strip()

    @property
    def display_color(self) -> str:
        return str(self.profile.get("color") or "green").strip() or "green"

    def set_profile(self, name: str | None = None, color: str | None = None) -> None:
        with self._lock:
            if not self.unlocked:
                raise RuntimeError("库是锁着的")
            assert self.data is not None
            prof = dict(self.data.get("profile") or {})
            if name is not None:
                prof["name"] = str(name).strip()[:16]
            if color is not None:
                prof["color"] = str(color).strip() or "green"
            self.data["profile"] = prof
            self._save_locked()

    def verify_master(self, master: str) -> bool:
        """不改状态，只验证主密码对不对（用于"查看密码"的二次确认）。"""
        if self.env is None:
            return False
        try:
            fmt.open_envelope(master, self.env)
            return True
        except (BadPassword, BadEnvelope):
            return False

    # ---------- 救援码 ----------

    @property
    def has_recovery(self) -> bool:
        return fmt.has_recovery(self.env)

    def recovery_code(self) -> str:
        """已设救援码时返回明文码（解锁后才给，用于再看一眼/另存一份）。"""
        if not self.unlocked:
            raise RuntimeError("库是锁着的")
        return str((self.data or {}).get("recovery", {}).get("code") or "")

    def enable_recovery(self, code: str | None = None) -> str:
        """生成（或写入指定）救援码。需要已解锁。返回最终使用的码。"""
        with self._lock:
            if not self.unlocked:
                raise RuntimeError("库是锁着的")
            assert self.key is not None and self.data is not None
            code = fmt.new_recovery_code() if not code else code
            if len(fmt.normalize_code(code)) < fmt.CODE_GROUPS * fmt.CODE_PER:
                raise ValueError("救援码太短")
            self.data["recovery"] = {"code": code, "createdAt": fmt.now_iso()}
            self.env = dict(self.env or {})
            self.env["recovery"] = fmt.wrap_recovery(self.key, code)
            self._save_locked()
            return code

    def disable_recovery(self) -> None:
        with self._lock:
            if not self.unlocked:
                raise RuntimeError("库是锁着的")
            assert self.data is not None
            self.data.pop("recovery", None)
            self.env = dict(self.env or {})
            self.env.pop("recovery", None)
            self._save_locked()

    def unlock_with_recovery(self, code: str) -> None:
        """用救援码解锁；主密码不变（不自动重置）。"""
        if self.env is None:
            self.load()
        payload, key = fmt.open_recovery(self.env, code)
        payload.setdefault("entries", [])
        payload.setdefault("settings", empty_payload()["settings"])
        payload.setdefault("audit", [])
        payload.setdefault("trash", [])
        self.data, self.key = payload, key
        self._ensure_vault_id()
        self.touch()

    def unlock_with_key(self, key: bytes) -> None:
        """拿着内容密钥直接解锁（托管解锁用：密钥来自 DPAPI 封包，不经主密码）。"""
        if self.env is None:
            self.load()
        payload = fmt.open_with_key(key, self.env)
        payload.setdefault("entries", [])
        payload.setdefault("settings", empty_payload()["settings"])
        payload.setdefault("audit", [])
        payload.setdefault("trash", [])
        self.data, self.key = payload, bytes(key)
        self._ensure_vault_id()
        self.touch()

    def lock(self) -> None:
        self.data = None
        self.key = None

    def touch(self) -> None:
        self._last_touch = time.time()

    def idle_seconds(self) -> float:
        return time.time() - self._last_touch

    def should_autolock(self) -> bool:
        if not self.unlocked:
            return False
        minutes = int((self.data.get("settings") or {}).get("autolockMinutes") or 5)
        return self.idle_seconds() > minutes * 60

    # ---------- 读写 ----------

    def save(self) -> None:
        with self._lock:
            self._save_locked()

    def _save_locked(self) -> None:
        if not self.unlocked:
            raise RuntimeError("库是锁着的")
        assert self.data is not None and self.key is not None
        # 复用同一把密钥重新加密：只换 IV，不重新派生（否则每次保存要 600ms）
        vid = self._ensure_vault_id()
        iv = secrets.token_bytes(fmt.IV_LEN)
        plain = json.dumps(self.data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ct = AESGCM(self.key).encrypt(iv, plain, fmt.AAD)
        env = dict(self.env or {})
        env.update({"app": fmt.APP, "v": fmt.VERSION, "iv": fmt.b64e(iv),
                    "ct": fmt.b64e(ct), "savedAt": fmt.now_iso(),
                    "vaultId": vid})

        meta = self._read_meta()
        version = int(meta.get("version") or 0) + 1
        if self.exists:
            self._rolling_backup()          # 先留旧版本，再覆盖
            self._tiered_backup()           # 当天/当周的第一份，留得远一点
        fmt.write_file_atomic(self.path, env)   # 临时文件 + os.replace，写一半断电也不会坏库
        st = os.stat(self.path)
        self._write_meta({"version": version, "savedAt": env["savedAt"],
                          "size": st.st_size, "host": socket.gethostname(),
                          "mtime": int(st.st_mtime)})
        self.env = env
        self._disk_sig = self._signature()
        self._mirror_after_save()

    def change_master(self, old: str, new: str) -> None:
        with self._lock:
            self._change_master_locked(old, new)

    def _change_master_locked(self, old: str, new: str) -> None:
        if not self.verify_master(old):
            raise BadPassword("原主密码不对")
        if not self.unlocked:
            self.unlock(old)
        assert self.data is not None
        env, key = fmt.seal(new, self.data)   # 新 salt
        env["vaultId"] = self._ensure_vault_id()
        # 换了主密码 → key 变了，旧包裹作废，必须用存量救援码重包一遍
        code = str((self.data.get("recovery") or {}).get("code") or "")
        if code:
            env["recovery"] = fmt.wrap_recovery(key, code)
        if self.exists:
            self._rolling_backup()
            self._tiered_backup()
        fmt.write_file_atomic(self.path, env)
        st = os.stat(self.path)
        version = int(self._read_meta().get("version") or 0) + 1
        self._write_meta({"version": version, "savedAt": env["savedAt"], "size": st.st_size,
                          "host": socket.gethostname(), "mtime": int(st.st_mtime)})
        self.env, self.key = env, key
        self._disk_sig = self._signature()
        self._mirror_after_save()

    # ---------- 条目 ----------

    def entries(self, include_deleted: bool = False) -> list[dict]:
        assert self.data is not None
        items = self.data.get("entries") or []
        return items if include_deleted else [e for e in items if not e.get("deletedAt")]

    def trash_items(self, include_purged: bool = False) -> list[dict]:
        """回收站里的条目。焚毁后的墓碑默认不返回（界面上就是"彻底删掉了"）。"""
        items = list((self.data or {}).get("trash") or [])
        if include_purged:
            return items
        return [e for e in items if isinstance(e, dict) and not e.get("purged")]

    def get(self, entry_id: str) -> Optional[dict]:
        for item in (self.data or {}).get("entries") or []:
            if item.get("id") == entry_id:
                return item
        return None

    def upsert(self, entry: dict) -> dict:
        # 读-改-写要原子：局域网落盘线程同时也在并库，
        # 不持锁的话"刚新增的那条"会被对方那次 data.update 整段冲掉。
        with self._lock:
            return self._upsert_locked(entry)

    def _upsert_locked(self, entry: dict) -> dict:
        assert self.data is not None
        items = self.data.setdefault("entries", [])
        for idx, item in enumerate(items):
            if item.get("id") == entry.get("id"):
                # 密码变了，就把旧的留在 history 里：改错了还能翻回来
                old_pwd = item.get("password") or ""
                new_pwd = entry.get("password") or ""
                hist = list(entry.get("history") or item.get("history") or [])
                if old_pwd and old_pwd != new_pwd:
                    if not hist or hist[-1].get("password") != old_pwd:
                        hist.append({"password": old_pwd, "changedAt": fmt.now_iso()})
                entry["history"] = hist[-MAX_HISTORY:]
                # "上次用过"是运行时记的，编辑表单不带着它：
                # 直接整条替换会把它抹平（真 bug，改一次密码就等于没用过），这里补回
                for _k in ("lastUsed", "lastUsedAt"):
                    if not entry.get(_k) and item.get(_k):
                        entry[_k] = item[_k]
                items[idx] = entry
                break
        else:
            entry.setdefault("history", [])
            items.append(entry)
        self.save()
        return entry

    def mark_used(self, entry_id: str) -> None:
        with self._lock:
            entry = self.get(entry_id)
            if entry is None:
                return
            now = fmt.now_iso()
            # 两套字段都写：网页版读 lastUsed，桌面端读 lastUsedAt
            entry["lastUsed"] = now
            entry["lastUsedAt"] = now
            self.save()

    # ---------- 审计（随库加密保存，只记"谁动了哪条"，不记内容） ----------

    def audit(self, kind: str, target: str = "", result: str = "ok",
              subject: str = "", detail: str = "") -> None:
        if not self.unlocked:
            return
        with self._lock:
            assert self.data is not None
            log = self.data.setdefault("audit", [])
            log.append({"at": fmt.now_iso(), "kind": kind, "target": target,
                        "result": result, "subject": fingerprint(subject),
                        "detail": detail})
            del log[:-MAX_AUDIT]
            self.save()

"""落盘镜像：每次主库存盘后，把加密信封原样拷一份到固定路径。

给巧手/Mindreach 读的就是这份拷贝——它永远只读到密文，看不到任何明文条目。

口径（与 pwm/format.py 的信封冻结口径一致）：
- 直接复制 .pvault 文件字节，不重新序列化，避免格式漂移；
- 临时唯一文件名 + os.replace 原子替换，任何时刻读不到半个 JSON；
- 目录不存在 / 只读 / 并发等所有 IO 异常一律吞掉，绝不影响主保存；
- 同一来源 1 秒内重复调用只落一次（节流）。

目标目录优先级：
    1. 环境变量 PWM_MIRROR_DIR
    2. ui.json 的 mirrorDir（i18n.get_pref/set_pref 读写）
    3. C:\\Apps\\DeskPilot 存在时 → C:\\Apps\\DeskPilot\\vault
    4. 兜底：%LOCALAPPDATA%\\PwmVault\\mirror

文件命名（按 vaults.all_vaults 的顺序对应）：
    vault.pvault   → pwm-backup.json
    vault-2.pvault → pwm-backup-2.json
    vault-3.pvault → pwm-backup-3.json
"""
from __future__ import annotations

import os
import re
import time
import uuid

try:
    from i18n import get_pref, set_pref  # noqa: F401  (app 层已在 sys.path)
except Exception:  # pragma: no cover - 后端单测可独立跑
    get_pref = lambda key, default=None: default  # type: ignore
    set_pref = lambda key, value: None  # type: ignore

MIRROR_ENV = "PWM_MIRROR_DIR"
ENABLED_PREF = "mirrorEnabled"
DIR_PREF = "mirrorDir"
THROTTLE_SECONDS = 1.0
# 巧手改名叫 Mindreach 后目录跟着换了；旧的 DeskPilot 目录还在的机器也照顾到
_APP_DIRS = (r"C:\Apps\Mindreach", r"C:\Apps\DeskPilot")

# vault.pvault / vault-2.pvault / vault-3.pvault …
_NAME_RE = re.compile(r"^vault(?:-(\d+))?\.pvault$", re.IGNORECASE)


def mirror_name(vault_path: str) -> str:
    """库文件 → 镜像文件名。认不出命名规则时退回安全的默认名。"""
    base = os.path.basename(vault_path)
    m = _NAME_RE.match(base)
    if not m:
        return "pwm-backup.json"
    n = m.group(1)
    return f"pwm-backup-{n}.json" if n else "pwm-backup.json"


def resolve_dir() -> str:
    """按优先级解出镜像目录（不保证存在，写的时候再建）。"""
    env_dir = os.environ.get(MIRROR_ENV)
    if env_dir and env_dir.strip():
        return env_dir.strip()
    pref_dir = str(get_pref(DIR_PREF, "") or "").strip()
    if pref_dir:
        # 老配置里存的是 C:\Apps\DeskPilot\vault：巧手改名后目录搬走了，
        # 这里按同样相对位置接到新根，不用用户去设置里手改。
        if pref_dir.lower().startswith(_APP_DIRS[1].lower()) and os.path.isdir(_APP_DIRS[0]):
            return os.path.join(_APP_DIRS[0], os.path.relpath(pref_dir, _APP_DIRS[1]))
        return pref_dir
    for root in _APP_DIRS:
        if os.path.isdir(root):
            return os.path.join(root, "vault")
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PwmVault", "mirror")


class Mirror:
    """落盘镜像通道。Vault 在主库存盘成功后调 mirror(vault)。"""

    def __init__(self) -> None:
        self._last: dict[str, float] = {}

    # ------------------------------------------------------------------ 开关
    @staticmethod
    def _enabled() -> bool:
        return bool(get_pref(ENABLED_PREF, True))

    # ------------------------------------------------------------------ 入口
    def mirror(self, vault) -> None:
        if not self._enabled():
            return
        src = getattr(vault, "path", "")
        if not src:
            return
        now = time.monotonic()
        last = self._last.get(src, 0.0)
        if now - last < THROTTLE_SECONDS:
            return
        self._last[src] = now
        try:
            self._copy_atomic(src, os.path.join(resolve_dir(), mirror_name(src)))
        except OSError:
            # 镜像失败不能挡主保存；留着下次落盘再补
            pass
        except Exception:
            pass

    # ------------------------------------------------------------------ 原子拷贝
    @staticmethod
    def _copy_atomic(src: str, dst: str) -> None:
        if not os.path.exists(src):
            return
        with open(src, "rb") as fh:
            data = fh.read()
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        tmp = f"{dst}.{os.getpid()}-{uuid.uuid4().hex[:8]}.tmp"
        try:
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, dst)
        finally:
            try:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            except OSError:
                pass

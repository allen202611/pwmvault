"""快捷解锁通道：本机包裹的库密钥，只解"本机这层"，主密码永远是后备。

安全模型（信封格式一个字节不动）：
    - 32 字节随机设备密钥，用 Windows DPAPI（用户作用域）加密落盘；
    - 库密钥用 AES-GCM(设备密钥) 包裹，连同 DPAPI 密文一起存 unlock.json；
    - 文件里绝不出现主密码、明文库密钥；所有通道只解包裹，不碰信封。

四个通道：
    hello  Windows Hello 人脸 / 指纹（UserConsentVerifier）
    nfc    PC/SC 读卡 UID，插入式钥匙 + 设备密钥双要素，拔卡即失效
    phone  离线 TOTP 验证器（otpauth 链接 / 二维码文本），不开放任何端口
    voice  仅二次确认（固定口令短语），必须叠加设备密钥

不可用的通道诚实标 available=False + 原因，不用"假成功"兜底。
"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import secrets
import subprocess
import tempfile
import time
import uuid
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

try:  # pwm 包与 app 目录并列；测试会把两条根都塞进 sys.path
    from pwm import format as fmt
    from pwm import totp as pwm_totp
except Exception:  # 极端情况下路径没装好，保持导入不崩，调用时再报错
    fmt = None
    pwm_totp = None

CHANNELS = ("hello", "nfc", "phone", "voice")

CHANNEL_LABELS = {
    "hello": "Windows Hello",
    "nfc": "NFC 卡",
    "phone": "手机验证器",
    "voice": "语音确认",
}

DEVICE_AAD = b"pwm-v2-unlock"
DEVICE_KEY_LEN = 32
UNLOCK_IV_LEN = 12
PHONE_PERIOD = 30
PHONE_MAX_FAIL = 3

# DPAPI 标志：CRYPTPROTECT_UI_FORBIDDEN —— 绝不弹任何系统授权窗
_DPAPI_UI_FORBIDDEN = 0x1


# -------------------------------------------------------------------------- 工具
def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _default_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PwmVault")


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_ulong),
                ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi_protect(data: bytes) -> bytes:
    """用户作用域 DPAPI 加密（用户登录态才能解，换账户解不开）。"""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    blob_in = _DATA_BLOB(len(data),
                         (ctypes.c_ubyte * len(data)).from_buffer_copy(data))
    blob_out = _DATA_BLOB()
    ok = crypt32.CryptProtectData(ctypes.byref(blob_in), None, None, None, None,
                                  _DPAPI_UI_FORBIDDEN, ctypes.byref(blob_out))
    if not ok:
        raise OSError("CryptProtectData 失败")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _dpapi_unprotect(blob: bytes) -> bytes:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    blob_in = _DATA_BLOB(len(blob),
                         (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob))
    blob_out = _DATA_BLOB()
    desc = ctypes.c_wchar_p()
    ok = crypt32.CryptUnprotectData(ctypes.byref(blob_in), ctypes.byref(desc),
                                    None, None, None, _DPAPI_UI_FORBIDDEN,
                                    ctypes.byref(blob_out))
    if not ok:
        raise OSError("CryptUnprotectData 失败（可能换了 Windows 账户或重装系统）")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)
        if desc:
            kernel32.LocalFree(desc)


def _wrap(secret: bytes, key: bytes) -> dict:
    iv = secrets.token_bytes(UNLOCK_IV_LEN)
    ct = AESGCM(key).encrypt(iv, secret, DEVICE_AAD)
    return {"iv": _b64e(iv), "ct": _b64e(ct)}


def _unwrap(block: dict, key: bytes) -> bytes:
    return AESGCM(key).decrypt(_b64d(block["iv"]), _b64d(block["ct"]), DEVICE_AAD)


# -------------------------------------------------------------------------- 通道探测
def _run_ps(script: str, timeout: float = 8.0) -> tuple[int, str]:
    """跑一段内联 PowerShell，回 (返回码, 输出)。不联网、不弹窗。"""
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-Command", script],
            capture_output=True, text=True, timeout=timeout, check=False)
        return proc.returncode, (proc.stdout or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    except Exception as exc:  # PowerShell 起不来也算不可用
        return 1, str(exc)


def _run_hello_ps(request_message: Optional[str], timeout: float = 8.0) -> tuple[int, str]:
    """跑 Hello 专用 WinRT 脚本（Await 泛型模板）。

    request_message 为 None 时只查可用性；否则弹系统 Hello 窗做真实验证。
    脚本落临时文件，避开 -Command 的泛型重载解析问题。
    """
    if request_message is None:
        rt = "Windows.Security.Credentials.UI.UserConsentVerifierAvailability"
        op = "CheckAvailabilityAsync()"
    else:
        msg = str(request_message).replace("'", "''")
        rt = "Windows.Security.Credentials.UI.UserConsentVerificationResult"
        op = f"RequestVerificationAsync('{msg}')"
    script = f"""Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Security.Credentials.UI.UserConsentVerifier,Windows.Security.Credentials.UI,ContentType=WindowsRuntime] | Out-Null
$rt = [{rt}]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
}})[0]
function Await($asyncOp) {{
    $asTask = $asTaskGeneric.MakeGenericMethod($rt)
    $netTask = $asTask.Invoke($null, @($asyncOp))
    $netTask.Wait(8000) | Out-Null
    return $netTask.Result
}}
$op = [Windows.Security.Credentials.UI.UserConsentVerifier]::{op}
$res = Await $op
Write-Output $res.ToString()
"""
    tmp = os.path.join(tempfile.gettempdir(), "pwm_unlock_hello.ps1")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(script)
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", tmp],
            capture_output=True, text=True, timeout=timeout, check=False)
        return proc.returncode, (proc.stdout or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    except Exception as exc:
        return 1, str(exc)


def _probe_hello() -> tuple[bool, str]:
    """Windows Hello 可用性。先探 winrt/winsdk；没有就内联 WinRT 调用。"""
    # 1) 直连 WinRT 包（本环境默认没装，装上时走这条）
    try:  # pragma: no cover - 依赖机器上是否装了 winrt
        from winrt.windows.security.credentials.ui import (  # type: ignore
            UserConsentVerifier)
        avail = UserConsentVerifier.check_availability_async()
        try:
            state = avail.get()
        except AttributeError:
            state = avail
        name = str(state).split(".")[-1]
        if name == "Available":
            return True, "Windows Hello 人脸/指纹可用"
        return False, f"Hello 状态：{name}"
    except Exception:
        pass

    # 2) PowerShell 内联 WinRT：只查可用性，不弹验证窗（CheckAvailabilityAsync 不提示）
    rc, out = _run_hello_ps(None, timeout=10.0)
    if rc == 0 and out:
        state = out.split("\n")[0].strip()
        reasons = {
            "Available": "Windows Hello 人脸/指纹可用",
            "DeviceNotPresent": "本机没有指纹/人脸设备",
            "NotConfigured": "Windows Hello 尚未在系统里设置",
            "UserNotPresent": "未检测到登录用户",
        }
        return state == "Available", reasons.get(state, f"Hello 状态：{state}")
    if rc == 124:
        return False, "Hello 探测超时，暂不可用"
    return False, "WinRT 不可用，Hello 通道不可用"


def hello_request(message: str = "解锁密码保险柜") -> tuple[bool, str]:
    """真机上弹系统 Hello 窗做人脸/指纹确认。返回 (是否通过, 原因)。

    自动化测试不调这个：try_unlock 用 ctx.consent_ok 喂结果。
    """
    rc, out = _run_hello_ps(message, timeout=10.0)
    if rc == 0 and out:
        state = out.split("\n")[0].strip()
        if state == "Verified":
            return True, "Hello 已确认"
        reasons = {
            "DeviceNotPresent": "本机没有指纹/人脸设备",
            "NotConfigured": "Windows Hello 尚未在系统里设置",
            "UserNotPresent": "未检测到登录用户",
            "UserCanceled": "已取消 Hello 验证",
            "AttemptFailed": "人脸/指纹识别未通过",
            "SystemLocked": "系统已锁定",
        }
        return False, reasons.get(state, f"Hello 状态：{state}")
    if rc == 124:
        return False, "Hello 验证超时"
    return False, "WinRT 不可用，Hello 通道不可用"


def _probe_nfc() -> tuple[bool, str]:
    """PC/SC 读卡器探测：有读卡器才算可用（插卡与否不影响探测）。"""
    try:
        sc = ctypes.windll.winscard
        ctx = ctypes.c_void_p()
        rc = sc.SCardEstablishContext(0, None, None, ctypes.byref(ctx))
        if rc != 0:
            return False, "PC/SC 上下文建立失败"
        try:
            n = ctypes.c_long(0)
            rc = sc.SCardListReadersW(ctx, None, None, ctypes.byref(n))
            if rc != 0:
                return False, "枚举读卡器失败"
            if n.value <= 1:  # 空列表只占一个结束符
                return False, "未检测到 PC/SC 读卡器"
            buf = ctypes.create_unicode_buffer(n.value)
            sc.SCardListReadersW(ctx, None, buf, ctypes.byref(n))
            names = [x for x in
                     buf.raw.decode("utf-16-le", errors="ignore").split("\x00") if x]
            return True, f"PC/SC 读卡器 {len(names)} 个"
        finally:
            sc.SCardReleaseContext(ctx)
    except Exception as exc:
        return False, f"读卡器探测失败：{exc}"


def _probe_phone() -> tuple[bool, str]:
    """离线 TOTP：只依赖标准库，不联网、不开端口。"""
    try:
        import hmac  # noqa: F401
        import base64  # noqa: F401
        import hashlib  # noqa: F401
        return True, "手机验证器离线配对（TOTP），不联网"
    except Exception as exc:
        return False, f"标准库不可用：{exc}"


def _probe_voice() -> tuple[bool, str]:
    """System.Speech 程序集能否加载（识别还需麦克风，真机验证时确认）。"""
    ps = ("Add-Type -AssemblyName System.Speech; "
          "if ($?) { Write-Output 'ok' } else { Write-Output 'no' }")
    rc, out = _run_ps(ps, timeout=8.0)
    if rc == 0 and out.startswith("ok"):
        return True, "系统语音识别可用（需麦克风）"
    if rc == 124:
        return False, "语音识别探测超时"
    return False, "System.Speech 不可用，语音通道不可用"


def voice_request(phrase: str = "解开保险柜", timeout_ms: int = 5000) -> tuple[bool, str]:
    """真机上用 System.Speech 识别固定口令短语。返回 (是否通过, 原因)。

    识别只作二次确认；真正开门仍要叠加设备密钥。自动化测试不调这个，
    try_unlock 用 ctx.voice_ok 喂结果。缺麦克风/识别引擎时诚实返回不可用。
    """
    safe = str(phrase).replace("'", "''")
    ps = f"""Add-Type -AssemblyName System.Speech
try {{
  $rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine
  $gb = New-Object System.Speech.Recognition.GrammarBuilder
  $gb.Append('{safe}')
  $rec.LoadGrammar((New-Object System.Speech.Recognition.Grammar($gb)))
  $rec.SetInputToDefaultAudioDevice()
  $res = $rec.Recognize([TimeSpan]::FromMilliseconds({int(timeout_ms)}))
  if ($res -and $res.Text -like '*解开*') {{ Write-Output 'ok' }} else {{ Write-Output 'no' }}
  $rec.Dispose()
}} catch {{ Write-Output 'no' }}
"""
    rc, out = _run_ps(ps, timeout=timeout_ms / 1000 + 3.0)
    if rc == 0 and out.startswith("ok"):
        return True, "语音口令已确认"
    if rc == 124:
        return False, "语音识别超时"
    return False, "未识别到口令短语（或麦克风不可用）"


_PROBES = {"hello": _probe_hello, "nfc": _probe_nfc,
           "phone": _probe_phone, "voice": _probe_voice}


# -------------------------------------------------------------------------- 读卡器读 UID
def read_nfc_uid() -> Optional[str]:
    """尽力读当前卡片 UID（十六进制大写）。读不到返回 None。"""
    try:
        sc = ctypes.windll.winscard
        ctx = ctypes.c_void_p()
        if sc.SCardEstablishContext(0, None, None, ctypes.byref(ctx)) != 0:
            return None
        try:
            n = ctypes.c_long(0)
            if sc.SCardListReadersW(ctx, None, None, ctypes.byref(n)) != 0:
                return None
            if n.value <= 1:
                return None
            buf = ctypes.create_unicode_buffer(n.value)
            if sc.SCardListReadersW(ctx, None, buf, ctypes.byref(n)) != 0:
                return None
            readers = [x for x in
                       buf.raw.decode("utf-16-le", errors="ignore").split("\x00") if x]
            if not readers:
                return None
            hcard = ctypes.c_void_p()
            proto = ctypes.c_ulong()
            if sc.SCardConnectW(ctx, readers[0], 2, 0, ctypes.byref(hcard),
                                ctypes.byref(proto)) != 0:
                return None
            try:
                # APDU: FF CA 00 00 00  取卡 UID（GET DATA）
                apdu = bytes([0xFF, 0xCA, 0x00, 0x00, 0x00])
                # 构造 SCARD_IO_REQUEST
                io_req = (ctypes.c_ulong * 2)(0, 0)
                send_len = ctypes.c_ulong(len(apdu))
                recv = ctypes.create_string_buffer(64)
                recv_len = ctypes.c_ulong(64)
                raw = (ctypes.c_ubyte * len(apdu)).from_buffer_copy(apdu)
                rc = sc.SCardTransmit(hcard, ctypes.byref(io_req), raw, send_len,
                                      None, recv, ctypes.byref(recv_len))
                if rc != 0:
                    return None
                data = recv.raw[:recv_len.value]
                if len(data) < 2 or data[-2] != 0x90 or data[-1] != 0x00:
                    return None
                uid = data[:-2]
                return uid.hex().upper()
            finally:
                sc.SCardDisconnect(hcard, 0)
        finally:
            sc.SCardReleaseContext(ctx)
    except Exception:
        return None


# -------------------------------------------------------------------------- 管理器
class UnlockManager:
    """统一封装四个快捷解锁通道的开启 / 吊销 / 状态 / 解锁。"""

    def __init__(self, data_dir: Optional[str] = None):
        self._dir = data_dir or _default_dir()
        self._store_path = os.path.join(self._dir, "unlock.json")
        self._store = self._read_store()

    # ---- 存储 ----
    def _read_store(self) -> dict:
        try:
            with open(self._store_path, "r", encoding="utf-8") as fh:
                data = json.load(fh) or {}
            if isinstance(data, dict):
                data.setdefault("device", {})
                data.setdefault("channels", {})
                return data
        except (OSError, ValueError):
            pass
        return {"version": 1, "device": {}, "channels": {}}

    def _persist(self) -> None:
        os.makedirs(self._dir, exist_ok=True)
        tmp = f"{self._store_path}.{os.getpid()}-{uuid.uuid4().hex[:8]}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._store, fh, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self._store_path)
        finally:
            try:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            except OSError:
                pass

    def _device_key(self) -> bytes:
        """取设备密钥；没有就生成一把并 DPAPI 落盘。"""
        blob = self._store.get("device", {}).get("dpapi")
        if blob:
            return _dpapi_unprotect(_b64d(blob))
        dk = secrets.token_bytes(DEVICE_KEY_LEN)
        self._store["device"] = {"dpapi": _b64e(_dpapi_protect(dk)),
                                 "boundAt": _now_iso()}
        self._persist()
        return dk

    # ---- 探测 / 状态 ----
    def available_map(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for ch in CHANNELS:
            ok, reason = _PROBES[ch]()
            out[ch] = {"available": ok, "reason": reason}
        return out

    def state_quick(self, channel: str) -> dict:
        """不探测硬件的轻量状态：给锁屏每次刷新用。

        探测 hello/voice 要起 PowerShell（最长 10 秒），放在界面线程里会把
        锁屏卡住；已开启的通道在开启那一刻就探测过了，这里只读记录即可。
        """
        rec = self._store.get("channels", {}).get(channel)
        if rec is None:
            return {"enabled": False, "available": None, "reason": "",
                    "boundAt": None, "bound_at": None, "locked": False}
        return {"enabled": True, "available": True, "reason": "",
                "boundAt": rec.get("boundAt"), "bound_at": rec.get("boundAt"),
                "locked": bool(rec.get("locked"))}

    def state(self, channel: str) -> dict:
        rec = self._store.get("channels", {}).get(channel)
        ok, reason = _PROBES[channel]() if channel in _PROBES else (False, "未知通道")
        return {
            "enabled": rec is not None,
            "available": ok,
            "reason": reason,
            "boundAt": (rec or {}).get("boundAt"),
            "bound_at": (rec or {}).get("boundAt"),
            "locked": bool((rec or {}).get("locked")),
        }

    # ---- 开启 / 吊销 ----
    def enable(self, channel: str, vault_key: bytes, master_confirm: Optional[str] = None,
               vault=None, ctx: Optional[dict] = None) -> dict:
        """开启通道。

        master_confirm=None 表示"调用方已经当场核对过主密码"（主窗口有 5 分钟
        免重输窗口）；传字符串则在这里当场校验。vault 仍然要传，否则记不到
        envSalt，换主密码后就没法让旧包裹失效。
        """
        if channel not in CHANNELS:
            return {"ok": False, "reason": "未知通道"}
        ok, reason = _PROBES[channel]()
        if not ok:
            return {"ok": False, "reason": reason}
        if not isinstance(vault_key, (bytes, bytearray)) or len(vault_key) != DEVICE_KEY_LEN:
            return {"ok": False, "reason": "库密钥长度不对，拒绝包裹"}
        if vault is not None and master_confirm is not None \
                and not vault.verify_master(str(master_confirm or "")):
            return {"ok": False, "reason": "主密码不对，未开启"}

        dk = self._device_key()
        vault_key = bytes(vault_key)
        record: dict = {
            "boundAt": _now_iso(),
            "vaultPath": getattr(vault, "path", None),
            "envSalt": None,
            "wrapped": _wrap(vault_key, dk),
            "failCount": 0,
            "locked": False,
        }
        if vault is not None and getattr(vault, "env", None):
            record["envSalt"] = vault.env.get("kdf", {}).get("salt")

        if channel == "phone":
            secret = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
            record["secret"] = _wrap(secret.encode("utf-8"), dk)
            otpauth = (f"otpauth://totp/PwmVault:unlock?secret={secret}"
                       f"&issuer=PwmVault&digits=6&period={PHONE_PERIOD}")
            self._store["channels"][channel] = record
            self._persist()
            return {"ok": True, "reason": "", "otpauth": otpauth,
                    "secret": secret, "boundAt": record["boundAt"]}

        if channel == "nfc":
            uid = (ctx or {}).get("card_uid") or read_nfc_uid()
            if not uid:
                return {"ok": False, "reason": "请先把 NFC 卡贴在读卡器上再开启"}
            record["cardUid"] = str(uid).upper()
            self._store["channels"][channel] = record
            self._persist()
            return {"ok": True, "reason": "", "otpauth": None, "secret": None,
                    "boundAt": record["boundAt"]}

        # hello / voice：只叠设备密钥，不另存秘密
        self._store["channels"][channel] = record
        self._persist()
        return {"ok": True, "reason": "", "otpauth": None, "secret": None,
                "boundAt": record["boundAt"]}

    def disable(self, channel: str) -> dict:
        if channel not in CHANNELS:
            return {"ok": False, "reason": "未知通道"}
        self._store.get("channels", {}).pop(channel, None)
        self._persist()
        return {"ok": True, "reason": ""}

    # ---- 解锁 ----
    def _fail(self, channel: str, rec: dict, reason: str,
              count_fail: bool = False) -> tuple[bool, None, str]:
        if count_fail:
            rec["failCount"] = int(rec.get("failCount") or 0) + 1
            if rec["failCount"] >= PHONE_MAX_FAIL:
                rec["locked"] = True
                reason = "失败次数过多，该通道已锁定，请用主密码解锁后重新绑定"
            self._persist()
        return False, None, reason

    def try_unlock(self, channel: str, **ctx) -> tuple[bool, Optional[bytes], str]:
        rec = self._store.get("channels", {}).get(channel)
        if rec is None:
            return False, None, "该通道未开启"
        if rec.get("locked"):
            return False, None, "失败次数过多，该通道已锁定，请用主密码解锁后重新绑定"

        vault = ctx.get("vault")

        # 1) 设备密钥（DPAPI）先解，换账户/重装会在这里失败
        try:
            dk = self._device_key()
        except OSError as exc:
            return False, None, str(exc)

        # 2) 主密码变更校验：绑定时刻的 kdf salt 对不上，旧包裹作废。
        #    先于因子校验：换过主密码就直接提示重新绑定，不被因子错误盖过去。
        if vault is not None and getattr(vault, "env", None):
            now_salt = vault.env.get("kdf", {}).get("salt")
            if rec.get("envSalt") and now_salt and rec["envSalt"] != now_salt:
                return False, None, "主密码已变更，请重新绑定快捷解锁"
            if rec.get("vaultPath") and getattr(vault, "path", None) \
                    and rec["vaultPath"] != vault.path:
                return False, None, "包裹不属于当前库"

        # 3) 通道因子校验
        if channel == "hello":
            if not bool(ctx.get("consent_ok")):
                return self._fail(channel, rec, "未通过人脸/指纹确认")
        elif channel == "nfc":
            uid = ctx.get("card_uid") or read_nfc_uid()
            if not uid or str(uid).upper() != str(rec.get("cardUid") or "").upper():
                return self._fail(channel, rec, "卡片不匹配或未插卡")
        elif channel == "phone":
            code = str(ctx.get("code") or "").strip()
            try:
                secret = _unwrap(rec["secret"], dk).decode("utf-8")
            except (InvalidTag, OSError, KeyError, ValueError) as exc:
                return False, None, f"包裹解不开：{exc}"
            if not code or pwm_totp.code_at(secret, period=PHONE_PERIOD) != code:
                return self._fail(channel, rec, "手机验证码不对", count_fail=True)
        elif channel == "voice":
            if not bool(ctx.get("voice_ok")):
                return self._fail(channel, rec, "语音口令未识别通过")
        else:
            return False, None, "未知通道"

        # 4) 解出包裹的库密钥
        try:
            vault_key = _unwrap(rec["wrapped"], dk)
        except InvalidTag:
            return False, None, "包裹已损坏，拒绝解锁"
        if len(vault_key) != DEVICE_KEY_LEN:
            return False, None, "库密钥长度不对"

        return True, vault_key, ""

    # ---- 拿到 key 后开库：状态与正常 unlock 完全一致 ----
    @staticmethod
    def unlock_with_key(vault, key: bytes) -> None:
        if vault is None:
            raise ValueError("没有可解锁的库")
        if vault.env is None:
            vault.load()
        payload = fmt.open_with_key(bytes(key), vault.env)
        payload.setdefault("entries", [])
        from pwm.vault import empty_payload
        payload.setdefault("settings", empty_payload()["settings"])
        payload.setdefault("audit", [])
        payload.setdefault("trash", [])
        vault.data, vault.key = payload, bytes(key)
        vault.touch()

    # ---- 审计：kind="unlock"，result=通道-ok / fail ----
    @staticmethod
    def audit_result(vault, channel: str, ok: bool) -> None:
        if vault is None:
            return
        try:
            result = f"{channel}-ok" if ok else "fail"
            vault.audit("unlock", "vault", result)
        except Exception:
            pass


# 模块级单例（默认真实目录；测试用 UnlockManager(tempdir) 覆盖）
_default: Optional[UnlockManager] = None


def manager(data_dir: Optional[str] = None) -> UnlockManager:
    global _default
    if data_dir is not None:
        return UnlockManager(data_dir)
    if _default is None:
        _default = UnlockManager()
    return _default

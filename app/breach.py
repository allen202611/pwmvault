"""离线弱口令自检：本地规则语料 + 哈希索引，不联网、不下载语料。

定位（Keeper BreachWatch 的纯本地版）：
    密码库里那些"太常见、太好猜"的口令，在本机比对一遍就标出来。
    全部计算在进程内完成，不访问网络，也不写进库（纯展示用）。

红线：
    - 不引入任何联网模块（HTTP、套接字等），进程内不得出现外连。
    - 语料是**规则生成**的常见弱口令变体，覆盖有限；不是泄露库，更不是暗网监控。
    - 索引只存 SHA-256 前 8 字节，不存明文口令；生成走临时文件 + os.replace，
      多进程同时生成也不会把索引写坏。

索引格式：weak.idx 为纯二进制记录流，每条 8 字节（大端序），
记录 = SHA-256(口令 utf-8) 的前 8 字节，整体按字典序排序。
条目数 = 文件字节数 // 8。
"""

from __future__ import annotations

import bisect
import hashlib
import os
import threading
import time
import uuid

# ---------------------------------------------------------------------------
# 种子词：常见英文口令 / 中文拼音 / 键盘走位 / 站点品牌词
# ---------------------------------------------------------------------------

# 约 200 条流传最广的常见弱口令（英文 + 数字组合）。
_ENGLISH = [
    "password", "passw0rd", "passwd", "pass", "p@ssword", "p@ssw0rd",
    "admin", "administrator", "root", "guest", "user", "test", "demo",
    "login", "welcome", "welcome1", "changeme", "letmein", "letmeout",
    "qwerty", "qwertyuiop", "abc123", "abcdef", "abcd1234", "123456",
    "1234567", "12345678", "123456789", "1234567890", "111111",
    "000000", "666666", "888888", "123123", "121212", "112233",
    "iloveyou", "loveme", "lover", "love", "loved", "angel", "baby",
    "babe", "honey", "sweet", "sunshine", "princess", "secret", "shadow",
    "monkey", "dragon", "dragon1", "master", "superman", "batman",
    "robert", "thomas", "jordan", "michael", "jennifer", "charles",
    "andrew", "joshua", "joseph", "daniel", "andrea", "jessica",
    "merlin", "wizard", "computer", "internet", "service", "manager",
    "security", "access", "flower", "star", "moon", "sun", "wind",
    "water", "fire", "earth", "stone", "metal", "wood", "cloud",
    "happy", "lucky", "hello", "hello123", "freedom", "peace", "power",
    "money", "cash", "gold", "silver", "steel", "brave", "tiger",
    "lion", "eagle", "wolf", "bear", "fox", "cat", "dog", "fish",
    "horse", "rabbit", "panda", "koala", "snake", "spider", "shark",
    "dolphin", "whale", "eagle1", "falcon", "hawk", "snake1",
    "football", "baseball", "soccer", "basketball", "hockey", "tennis",
    "runner", "boxer", "racing", "cycling", "swimming", "skiing",
    "music", "dance", "movie", "film", "song", "guitar", "piano",
    "art", "photo", "game", "games", "player", "winner", "champion",
    "hero", "heroes", "legend", "myth", "god", "king", "queen",
    "prince", "duke", "lord", "knight", "warrior", "pirate", "ninja",
    "samurai", "viking", "elf", "dwarf", "gnome", "fairy", "witch",
    "ghost", "zombie", "vampire", "werewolf", "alien", "robot",
    "matrix", "neo", "trinity", "morpheus", "neo123", "matrix123",
    "default", "unknown", "anonymous", "nobody", "somebody", "everybody",
    "super", "user1", "user123", "test123", "guest123", "root123",
    "admin123", "admin1234", "admin1", "admin888", "admin666",
    "welcome123", "welcome11", "changeme1", "default1", "default123",
    "secret1", "secret123", "shadow1", "shadow123", "master1",
    "master123", "hello1", "hello12", "love1", "love123", "angel1",
    "baby1", "baby123", "honey1", "sunshine1", "flower1", "star1",
]

# 中文拼音 / 数字情话类（ASCII 可表示部分）。
_PINYIN = [
    "woaini", "woaini520", "aiwo", "woshini", "woshinide", "buzhidao",
    "wangyi", "qinghua", "beijing", "shanghai", "guangzhou", "shenzhen",
    "zhangwei", "liuyang", "chenjie", "yangyang", "haohao", "xinxin",
    "jiajia", "yaya", "bingbing", "xiaoming", "xiaohong", "zhangsan",
    "lisi", "wangwu", "zhaoliu", "fengjie", "chuntao", "dongmei",
    "xiuxiu", "yongyong", "taotao", "yuanyuan", "mengmeng", "ruirui",
    "tingting", "linlin", "feifei", "jingjing", "diudiu", "qiqi",
    "nike", "wangwang", "lijing", "zhangwei1", "liuyang1", "chenjie1",
    "5201314", "5211314", "1314520", "1314521", "520520", "5201314520",
    "520521", "521520", "13141314", "520530", "5301314", "94201314",
]

# 键盘走位（整行 / 斜向 / 常见连按）。
_KEYBOARD = [
    "qwerty", "qwertyuiop", "qwertyu", "qwertzuiop", "asdfgh",
    "asdfghj", "asdfghjkl", "zxcvbn", "zxcvbnm", "qaz", "wsx", "edc",
    "rfv", "tgb", "yhn", "ujm", "ik", "ol", "plm", "qazwsx",
    "qazwsxedc", "1qaz2wsx", "2wsx3edc", "3edc4rfv", "4rfv5tgb",
    "5tgb6yhn", "6yhn7ujm", "7ujm8ik", "8ik9ol", "9ol0p",
    "plmokn", "polkmnj", "okmijn", "ijnuhb", "uhbnvg", "hbvgfc",
    "bvgfcx", "vgfcxz", "gfcxza", "1234567890", "0987654321",
    "147258369", "159357", "963852741", "135790", "246810",
    "qwer1234", "qwerty123", "q1w2e3r4", "1q2w3e4r", "z1x2c3v4",
]

# 站点品牌词：取 src/app.js 的 19 个常用模板 id（与 app/screen_list 同一套站点库）。
_BRANDS = [
    "qq", "wechat", "douyin", "taobao", "alipay", "jd", "xhs", "bilibili",
    "weibo", "zhihu", "baidupan", "microsoft", "apple", "google", "github",
    "steam", "dingtalk", "mail163", "router",
]

_CATEGORY = {
    "english": "常见英文口令",
    "pinyin": "拼音弱口令",
    "keyboard": "键盘走位",
    "brand": "站点品牌词",
}

# 后缀：数字 0-99、年份 1940-2030、常见符号尾巴。
_DIGIT_SUFFIX = [str(i) for i in range(0, 100)]
_YEAR_SUFFIX = [str(y) for y in range(1940, 2031)]
_SYMBOL_SUFFIX = ["!", "!!", "123", "!@#"]
_SUFFIXES = _DIGIT_SUFFIX + _YEAR_SUFFIX + _SYMBOL_SUFFIX

# leet 替换：canonical 用数字，备选分别给 @ / $。
_LEET = {"a": "4", "o": "0", "i": "1", "e": "3", "s": "5"}
_LEET_ALT_A = {"a": "@"}
_LEET_ALT_S = {"s": "$"}


def _digest8(pwd: str) -> bytes:
    return hashlib.sha256(pwd.encode("utf-8")).digest()[:8]


def _leet(word: str, table: dict[str, str]) -> str:
    out = []
    for ch in word:
        low = ch.lower()
        out.append(table.get(low, ch))
    return "".join(out)


def _case_variants(word: str) -> list[str]:
    return [word, word.upper(), word.capitalize()]


def _candidates() -> dict[bytes, str]:
    """生成候选弱口令集合：hash8 -> 类别。重复口令先到先得。"""
    cand: dict[bytes, str] = {}

    def add(word: str, cat: str) -> None:
        if not word:
            return
        h = _digest8(word)
        if h not in cand:
            cand[h] = cat

    families = [
        ("english", _ENGLISH),
        ("pinyin", _PINYIN),
        ("keyboard", _KEYBOARD),
        ("brand", _BRANDS),
    ]
    for cat, seeds in families:
        for base in seeds:
            # 原样：三态大小写
            for w in _case_variants(base):
                add(w, cat)
            # leet：canonical / a→@ / s→$ 三种形态（只取小写）
            add(_leet(base, _LEET), cat)
            add(_leet(base, _LEET_ALT_A), cat)
            add(_leet(base, _LEET_ALT_S), cat)
            # 后缀追加：只挂在小写原样上，压住候选规模（leet 形态不挂后缀）
            for suf in _SUFFIXES:
                add(base + suf, cat)
    return cand


# ---------------------------------------------------------------------------
# 索引读写（临时文件 + os.replace，并发安全）
# ---------------------------------------------------------------------------

_IDX_NAME = "weak.idx"
_LOCK = threading.RLock()
_HASHES: list[bytes] = []
_CAT: dict[bytes, str] = {}
_IDX_PATH: str | None = None
_LOADED = False


def _default_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PwmVault")


def _resolve_path(path: str | None) -> str:
    if path:
        return path
    return os.path.join(_default_dir(), _IDX_NAME)


def _read_index(path: str) -> list[bytes]:
    with open(path, "rb") as fh:
        raw = fh.read()
    if len(raw) % 8 != 0:
        raise ValueError("索引长度不是 8 的整数倍")
    return [raw[i:i + 8] for i in range(0, len(raw), 8)]


def _replace_atomic(src: str, dst: str) -> None:
    """os.replace 带短暂重试：Windows 上目标文件可能被 Defender/索引器瞬锁。"""
    last: OSError | None = None
    for i in range(5):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            last = exc
            time.sleep(0.05 * (i + 1))
    raise last  # type: ignore[misc]


def _write_index_atomic(path: str, blobs: list[bytes]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    # 临时名唯一：pid + uuid，并发写互不截断（与 pwm.format 同一套做法）
    tmp = f"{path}.{os.getpid()}-{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp, "wb") as fh:
            for blob in blobs:
                fh.write(blob)
            fh.flush()
            os.fsync(fh.fileno())
        _replace_atomic(tmp, path)
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass


def build_index(force: bool = False, path: str | None = None) -> dict:
    """构建（或复用）弱口令索引。

    返回 {"count", "elapsed", "path", "rebuilt"}。
    已有有效索引且 force=False 时直接复用，不重复写盘。
    进程内加锁串行化；跨进程靠临时文件 + os.replace 原子替换，不会写坏。
    """
    global _HASHES, _CAT, _IDX_PATH, _LOADED
    target = _resolve_path(path)
    started = time.perf_counter()

    with _LOCK:
        if not force and os.path.exists(target):
            try:
                blobs = _read_index(target)
                if blobs:
                    _HASHES = blobs
                    # 索引只存哈希，类别表在内存里按规则语料重建
                    _CAT = _candidates()
                    _IDX_PATH = target
                    _LOADED = True
                    return {"count": len(blobs), "elapsed": time.perf_counter() - started,
                            "path": target, "rebuilt": False}
            except (OSError, ValueError):
                # 坏索引：重建一份
                pass

        cand = _candidates()
        blobs = sorted(cand.keys())
        _write_index_atomic(target, blobs)

        _HASHES = blobs
        _CAT = cand
        _IDX_PATH = target
        _LOADED = True
        return {"count": len(blobs), "elapsed": time.perf_counter() - started,
                "path": target, "rebuilt": True}


def _ensure_loaded() -> None:
    global _LOADED
    with _LOCK:
        if not _LOADED:
            build_index()


def _hit_hash(h: bytes) -> bool:
    i = bisect.bisect_left(_HASHES, h)
    return i < len(_HASHES) and _HASHES[i] == h


def weak_hit(pwd: str) -> bool:
    """口令是否命中本地弱口令索引。"""
    if not pwd:
        return False
    _ensure_loaded()
    return _hit_hash(_digest8(pwd))


def check_password(pwd: str) -> dict:
    """单条口令判定：{"hit": bool, "category": str|None}。"""
    if not pwd:
        return {"hit": False, "category": None}
    _ensure_loaded()
    h = _digest8(pwd)
    if _hit_hash(h):
        cat = _CAT.get(h)
        return {"hit": True, "category": _CATEGORY.get(cat, cat)}
    return {"hit": False, "category": None}


def check_entries(entries: list[dict]) -> dict:
    """批量比对：返回 {"hits": [{id, title, category}], "total": N}。

    回收站条目（deletedAt）不参与；只做本地比对，结果不落库。
    """
    hits: list[dict] = []
    for e in entries or []:
        if not isinstance(e, dict) or e.get("deletedAt"):
            continue
        pwd = e.get("password") or ""
        if not pwd:
            continue
        res = check_password(pwd)
        if res["hit"]:
            hits.append({
                "id": str(e.get("id") or ""),
                "title": str(e.get("title") or "未命名"),
                "category": res["category"],
            })
    return {"hits": hits, "total": len(hits)}


def index_path() -> str | None:
    _ensure_loaded()
    return _IDX_PATH


if __name__ == "__main__":
    # 直接跑：构建索引并打印规模/耗时/体积（离屏、离线）。
    info = build_index()
    size = os.path.getsize(info["path"])
    print(f"条目数 {info['count']}  耗时 {info['elapsed']*1000:.1f} ms  "
          f"体积 {size/1024:.1f} KB  路径 {info['path']}")

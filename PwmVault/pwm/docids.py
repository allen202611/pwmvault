"""证件号码校验器：纯标准库，不依赖 Qt / 第三方包。

公开接口（调用方已按此签名接线，不要改动）：
    check(kind, value) -> (是否通过, 不通过时的中文原因；通过时为 "")
    valid(kind, value) -> bool
    normalize(kind, value) -> str
    mask_last4(value) -> str
    mask_all(value, keep=0) -> str
    parse_date_any(text) -> str
    mrz_td3(lines) -> dict

各类算法出处、权重表与边界见 ``docs/证件校验说明.md``。
设计取向：宁可严格，调用方对不通过项只做警告、不拦死。
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Any

# --------------------------------------------------------------------------
# 通用工具
# --------------------------------------------------------------------------

# 统一社会信用代码字符集（不含 I O S V Z，避免抄写认错）
_USCC_CHARS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
_USCC_WEIGHTS = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28]

# 大陆居民身份证校验位权重（GB 11643-1999）
_CN_ID_WEIGHTS = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
_CN_ID_CHECK = "10X98765432"

# 台湾身分證字母映射（A=10 … Z=33，I/O 单独编号 34/35）
_TW_ID_LETTERS = {
    "A": 10, "B": 11, "C": 12, "D": 13, "E": 14, "F": 15, "G": 16, "H": 17,
    "I": 34, "J": 18, "K": 19, "L": 20, "M": 21, "N": 22, "O": 35, "P": 23,
    "Q": 24, "R": 25, "S": 26, "T": 27, "U": 28, "V": 29, "W": 32, "X": 30,
    "Y": 31, "Z": 33,
}

# 台灣統一編號权重（财政部 8 位统编规则）
_TW_UBN_WEIGHTS = [1, 2, 1, 2, 1, 2, 4, 1]

# IBAN 常见国家长度表（IBAN Registry）
_IBAN_LEN = {
    "DE": 22, "FR": 27, "GB": 22, "NL": 18, "ES": 24, "IT": 27,
    "CH": 21, "AT": 20, "IE": 22, "BE": 16, "PL": 28, "SE": 24,
}

# 英国 NI Number 禁用前缀
_UK_NINO_BAD_PREFIX = {"BG", "GB", "NK", "KN", "TN", "NT", "ZZ"}


def normalize(kind: str, value: str) -> str:
    """去空格 / 横线 / 全角转半角 / 大小写规范化。

    ``kind`` 保留给将来按证件类型做差异化清洗，目前各类统一走同一套规则。
    """
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value))
    text = "".join(ch for ch in text if not ch.isspace() and ch != "-")
    return text.upper()


def _split_digits(text: str) -> list[int]:
    return [int(ch) for ch in text]


# --------------------------------------------------------------------------
# 各证件类型内部校验，返回 (是否通过, 原因)
# --------------------------------------------------------------------------

def _check_cn_id(value: str) -> tuple[bool, str]:
    raw = normalize("cn_id", value)
    if len(raw) == 15 and raw.isdigit():
        return False, "老式 15 位身份证，请按 18 位填写"
    if len(raw) != 18:
        return False, "身份证号应为 18 位"
    if not raw[:17].isdigit():
        return False, "身份证号前 17 位应为数字"
    if raw[17] not in "0123456789X":
        return False, "身份证号末位应为数字或 X"
    # 出生日期：第 7~14 位 YYYYMMDD
    try:
        year = int(raw[6:10])
        month = int(raw[10:12])
        day = int(raw[12:14])
    except ValueError:
        return False, "身份证号出生日期格式不正确"
    today = date.today()
    if not (1900 <= year <= today.year):
        return False, f"身份证号出生年份应在 1900~{today.year} 之间"
    try:
        date(year, month, day)
    except ValueError:
        return False, "身份证号出生日期不是真实日期"
    # 加权求和 → 校验位
    total = sum(int(raw[i]) * _CN_ID_WEIGHTS[i] for i in range(17))
    expect = _CN_ID_CHECK[total % 11]
    if raw[17] != expect:
        return False, "身份证号校验位不正确"
    return True, ""


def _check_uscc(value: str) -> tuple[bool, str]:
    raw = normalize("uscc", value)
    if len(raw) != 18:
        return False, "统一社会信用代码应为 18 位"
    if any(ch in "IOSVZ" for ch in raw):
        return False, "统一社会信用代码不含字母 I/O/S/V/Z"
    if any(ch not in _USCC_CHARS for ch in raw):
        return False, "统一社会信用代码含非法字符"
    total = 0
    for i in range(17):
        total += _USCC_CHARS.index(raw[i]) * _USCC_WEIGHTS[i]
    expect = _USCC_CHARS[(31 - total % 31) % 31]
    if raw[17] != expect:
        return False, "统一社会信用代码校验位不正确"
    return True, ""


def _check_cn_passport(value: str) -> tuple[bool, str]:
    raw = normalize("cn_passport", value)
    if re.fullmatch(r"[EG]\d{8}", raw):
        return True, ""
    if re.fullmatch(r"[DSP]\d{8}", raw):
        return True, "老式护照号"
    return False, "护照号应为 E/G 加 8 位数字（老式 D/S/P 开头亦可）"


def _check_cn_driver_no(value: str) -> tuple[bool, str]:
    raw = normalize("cn_driver_no", value)
    if not re.fullmatch(r"\d{12}", raw):
        return False, "驾驶证档案编号应为 12 位数字"
    return True, ""


def _check_cn_vehicle_no(value: str) -> tuple[bool, str]:
    raw = normalize("cn_vehicle_no", value)
    if not re.fullmatch(r"[一-龥][A-Z]\d{5,6}", raw):
        return False, "行驶证号应为省份简称 + 字母 + 5~6 位数字"
    return True, ""


def _check_tw_id(value: str) -> tuple[bool, str]:
    raw = normalize("tw_id", value)
    if not re.fullmatch(r"[A-Z]\d{9}", raw):
        return False, "台湾身分證应为 1 位字母 + 9 位数字"
    letter, digits = raw[0], raw[1:]
    v = _TW_ID_LETTERS[letter]
    tens, ones = v // 10, v % 10
    total = tens + ones * 9
    weights = [8, 7, 6, 5, 4, 3, 2, 1]
    for i in range(8):
        total += int(digits[i]) * weights[i]
    total += int(digits[8])  # 末位
    if total % 10 != 0:
        return False, "台湾身分證校验位不正确"
    return True, ""


def _check_tw_ubn(value: str) -> tuple[bool, str]:
    raw = normalize("tw_ubn", value)
    if not re.fullmatch(r"\d{8}", raw):
        return False, "台灣統一編號应为 8 位数字"

    def _digit_sum(n: int) -> int:
        return sum(int(c) for c in str(n))

    total = sum(_digit_sum(int(d) * w) for d, w in zip(raw, _TW_UBN_WEIGHTS))
    ok = total % 5 == 0
    # 第 7 位原值为 7 时，允许用 1*4=4 的替代算法再算一遍
    if not ok and raw[6] == "7":
        alt = total - _digit_sum(7 * 4) + 1 * 4
        ok = alt % 5 == 0
    if not ok:
        return False, "台灣統一編號校验位不正确"
    return True, ""


def _check_hk_id(value: str) -> tuple[bool, str]:
    raw = normalize("hk_id", value)
    m = re.fullmatch(r"([A-Z]{1,2})(\d{6})([0-9A])", raw)
    if not m:
        return False, "香港身份證应为 1~2 位字母 + 6 位数字 + 1 位校验字符"
    letters, digits, check = m.group(1), m.group(2), m.group(3)
    if len(letters) == 1:
        v = ord(letters) - 55  # A=10 … Z=35
        seq = [v // 10, v % 10] + [int(d) for d in digits]
    else:
        seq = [ord(letters[0]) - 55, ord(letters[1]) - 55] + [int(d) for d in digits]
    weights = [9, 8, 7, 6, 5, 4, 3, 2]
    total = sum(a * b for a, b in zip(seq, weights))
    chk = (11 - total % 11) % 11
    expect = "A" if chk == 10 else str(chk)
    if check != expect:
        return False, "香港身份證校验字符不正确"
    return True, ""


def _check_mo_id(value: str) -> tuple[bool, str]:
    raw = normalize("mo_id", value)
    if not re.fullmatch(r"[157]\d{7}", raw):
        return False, "澳门身份證应为 1/5/7 开头 + 7 位数字"
    # 澳门证校验位算法未公开，此处只做长度 / 前缀检查
    return True, "澳门证校验位未公开，仅校验格式"


def _check_hk_mainland_pass(value: str) -> tuple[bool, str]:
    raw = normalize("hk_mainland_pass", value)
    if not re.fullmatch(r"[HM]\d{8,10}", raw):
        return False, "回鄉證应为 H/M 开头 + 8~10 位数字"
    return True, ""


def _check_iban(value: str) -> tuple[bool, str]:
    raw = normalize("iban", value)
    if not raw.isalnum():
        return False, "IBAN 只能包含字母和数字"
    if not (15 <= len(raw) <= 34):
        return False, "IBAN 长度应在 15~34 位之间"
    country = raw[:2]
    if country in _IBAN_LEN and len(raw) != _IBAN_LEN[country]:
        return False, f"IBAN（{country}）长度应为 {_IBAN_LEN[country]} 位"
    rearranged = raw[4:] + raw[:4]
    numeric = "".join(
        str(ord(c) - 55) if c.isalpha() else c for c in rearranged
    )
    if int(numeric) % 97 != 1:
        return False, "IBAN 校验位不正确"
    return True, ""


def _check_us_ssn(value: str) -> tuple[bool, str]:
    raw = normalize("us_ssn", value)
    if not re.fullmatch(r"\d{9}", raw):
        return False, "美国 SSN 应为 9 位数字（可带连字符）"
    area, group, serial = raw[:3], raw[3:5], raw[5:]
    if area == "000" or area == "666" or area.startswith("9"):
        return False, "美国 SSN 区号不得为 000 / 666 / 9xx"
    if group == "00":
        return False, "美国 SSN 组号不得为 00"
    if serial == "0000":
        return False, "美国 SSN 序号不得为 0000"
    return True, ""


def _check_us_ein(value: str) -> tuple[bool, str]:
    raw = normalize("us_ein", value)
    if not re.fullmatch(r"\d{9}", raw):
        return False, "美国 EIN 应为 2 位 + 7 位数字（可带连字符）"
    return True, ""


def _check_us_itin(value: str) -> tuple[bool, str]:
    raw = normalize("us_itin", value)
    if not re.fullmatch(r"9\d{2}7\d{5}", raw):
        return False, "美国 ITIN 应为 9xx-7x-xxxx 格式"
    return True, ""


def _check_us_medicare(value: str) -> tuple[bool, str]:
    raw = str(value).strip().upper()
    if not re.fullmatch(r"\d[A-Z]\d{4}[A-Z]\d{3}[A-Z]?", raw):
        return False, "美国 Medicare 号格式不正确"
    return True, ""


def _check_a_number(value: str) -> tuple[bool, str]:
    raw = normalize("a_number", value)
    if not re.fullmatch(r"A?\d{8,9}", raw):
        return False, "绿卡 A-Number 应为 A 开头 + 8~9 位数字"
    return True, ""


def _check_uk_nino(value: str) -> tuple[bool, str]:
    raw = normalize("uk_nino", value)
    if not re.fullmatch(r"[A-Z]{2}\d{6}[A-D]", raw):
        return False, "英国 NI Number 应为 2 字母 + 6 数字 + A~D"
    if raw[:2] in _UK_NINO_BAD_PREFIX:
        return False, "英国 NI Number 前缀被禁用"
    return True, ""


def _check_uk_passport(value: str) -> tuple[bool, str]:
    raw = normalize("uk_passport", value)
    if not re.fullmatch(r"\d{9}", raw):
        return False, "英国护照号应为 9 位数字"
    return True, ""


def _luhn(digits: list[int]) -> bool:
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _check_ca_sin(value: str) -> tuple[bool, str]:
    raw = normalize("ca_sin", value)
    if not re.fullmatch(r"\d{9}", raw):
        return False, "加拿大 SIN 应为 9 位数字"
    if not _luhn(_split_digits(raw)):
        return False, "加拿大 SIN 校验位不正确（Luhn）"
    return True, ""


def _check_eu_personal_id(value: str) -> tuple[bool, str]:
    raw = normalize("eu_personal_id", value)
    if not re.fullmatch(r"[A-Z0-9]{6,20}", raw):
        return False, "欧洲身份证号应为 6~20 位字母数字"
    return True, ""


def _check_eu_vat(value: str) -> tuple[bool, str]:
    raw = normalize("eu_vat", value)
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{8,12}", raw):
        return False, "欧洲 VAT 号应为 2 位国家码 + 8~12 位字母数字"
    return True, ""


def _check_eu_ehic(value: str) -> tuple[bool, str]:
    raw = normalize("eu_ehic", value)
    if not re.fullmatch(r"\d{20}", raw):
        return False, "欧洲健康保险卡号应为 20 位数字"
    return True, ""


def _check_generic(value: str) -> tuple[bool, str]:
    raw = str(value or "")
    if not raw.strip():
        return False, "内容不能为空"
    if not (3 <= len(raw) <= 40):
        return False, "内容长度应在 3~40 位之间"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return False, "内容含控制字符"
    return True, ""


_CHECKERS = {
    "cn_id": _check_cn_id,
    "uscc": _check_uscc,
    "cn_passport": _check_cn_passport,
    "cn_driver_no": _check_cn_driver_no,
    "cn_vehicle_no": _check_cn_vehicle_no,
    "tw_id": _check_tw_id,
    "tw_ubn": _check_tw_ubn,
    "hk_id": _check_hk_id,
    "mo_id": _check_mo_id,
    "hk_mainland_pass": _check_hk_mainland_pass,
    "iban": _check_iban,
    "us_ssn": _check_us_ssn,
    "us_ein": _check_us_ein,
    "us_itin": _check_us_itin,
    "us_medicare": _check_us_medicare,
    "a_number": _check_a_number,
    "uk_nino": _check_uk_nino,
    "uk_passport": _check_uk_passport,
    "ca_sin": _check_ca_sin,
    "eu_personal_id": _check_eu_personal_id,
    "eu_vat": _check_eu_vat,
    "eu_ehic": _check_eu_ehic,
    "generic": _check_generic,
}


def check(kind: str, value: str) -> tuple[bool, str]:
    """校验证件号码，返回 (是否通过, 中文原因)。通过时原因为空串。"""
    checker = _CHECKERS.get(kind)
    if checker is None:
        return False, f"不支持的证件类型：{kind}"
    try:
        return checker(value)
    except Exception as exc:  # 校验器本身不允许把异常抛给界面
        return False, f"校验失败：{exc}"


def valid(kind: str, value: str) -> bool:
    """是否通过校验（check 的布尔版）。"""
    return check(kind, value)[0]


# --------------------------------------------------------------------------
# 打码
# --------------------------------------------------------------------------

def mask_last4(value: str) -> str:
    """保留末 4 位，其余打码，按 4 位一组展示，如 ``**** **** **** 1234``。"""
    raw = "".join(ch for ch in str(value or "") if not ch.isspace() and ch != "-")
    if len(raw) <= 4:
        return raw
    kept = raw[-4:]
    masked = "*" * (len(raw) - 4) + kept
    return " ".join(masked[i:i + 4] for i in range(0, len(masked), 4))


def mask_all(value: str, keep: int = 0) -> str:
    """除末 ``keep`` 位外全部打码；``keep=0`` 时整串打码，长度不变。"""
    raw = "".join(ch for ch in str(value or "") if not ch.isspace() and ch != "-")
    if keep <= 0:
        return "*" * len(raw)
    if len(raw) <= keep:
        return raw
    return "*" * (len(raw) - keep) + raw[-keep:]


# --------------------------------------------------------------------------
# 日期解析
# --------------------------------------------------------------------------

def _valid_date(y: int, m: int, d: int) -> bool:
    try:
        date(y, m, d)
        return 1900 <= y <= 2100
    except ValueError:
        return False


def parse_date_any(text: str) -> str:
    """识别常见证件日期写法，返回规范串；解析不了返回空串。

    支持：MM/YY、MM/YYYY、YYYY-MM-DD、YYYY/MM/DD、YYYY.MM.DD、``长期``。
    """
    if text is None:
        return ""
    raw = str(text).strip()
    if raw in ("长期", "永久", "长期有效"):
        return "长期"

    m = re.fullmatch(r"(\d{2})/(\d{2})", raw)  # MM/YY
    if m:
        mm, yy = int(m.group(1)), int(m.group(2))
        if 1 <= mm <= 12 and 0 <= yy <= 99:
            return f"{mm:02d}/{yy:02d}"
        return ""

    m = re.fullmatch(r"(\d{2})/(\d{4})", raw)  # MM/YYYY
    if m:
        mm, yyyy = int(m.group(1)), int(m.group(2))
        if 1 <= mm <= 12 and _valid_date(yyyy, mm, 1):
            return f"{mm:02d}/{yyyy}"
        return ""

    m = re.fullmatch(r"(\d{4})[-/.](\d{2})[-/.](\d{2})", raw)
    if m:
        yyyy, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if _valid_date(yyyy, mm, dd):
            return f"{yyyy:04d}-{mm:02d}-{dd:02d}"
        return ""

    return ""


# --------------------------------------------------------------------------
# MRZ TD3（护照机读码，两行 44 字符）
# --------------------------------------------------------------------------

def _mrz_char_value(ch: str) -> int:
    if ch == "<":
        return 0
    if ch.isdigit():
        return int(ch)
    return ord(ch) - 55  # A=10 … Z=35


def _mrz_check_digit(field: str) -> str:
    """TD3 校验位：权重 7,3,1 循环，'<' 按 0，结果对 10 取模。"""
    weights = [7, 3, 1]
    total = 0
    for i, ch in enumerate(field):
        total += _mrz_char_value(ch) * weights[i % 3]
    return str(total % 10)


def _mrz_date(raw: str) -> str:
    """YYMMDD → YYYY-MM-DD；00~39 归 20xx，40~99 归 19xx。"""
    if re.fullmatch(r"\d{6}", raw):
        yy, mm, dd = int(raw[:2]), int(raw[2:4]), int(raw[4:6])
        year = 2000 + yy if yy <= 39 else 1900 + yy
        if _valid_date(year, mm, dd):
            return f"{year:04d}-{mm:02d}-{dd:02d}"
    return ""


def mrz_td3(lines: list[str]) -> dict[str, Any]:
    """解析两行 44 字符的 TD3 护照机读码。

    返回 ``{ok, number, name, dob, expiry, nationality, checks:{...}}``；
    解析不了返回 ``{"ok": False}``。
    """
    fail: dict[str, Any] = {"ok": False}
    if not isinstance(lines, list) or len(lines) != 2:
        return fail
    try:
        l1, l2 = lines[0].strip(), lines[1].strip()
    except AttributeError:
        return fail
    if len(l1) != 44 or len(l2) != 44:
        return fail

    # 行 1：类型(0:2) + 签发国(2:5) + 姓名(5:44)
    name_field = l1[5:44]
    surname, _, given = name_field.partition("<<")
    name = " ".join(
        part.replace("<", " ").strip()
        for part in (surname, given.replace("<<", " "))
    ).strip()

    # 行 2：号码(0:9) + 校验(9) + 国籍(10:13) + 出生(13:19) + 校验(19)
    #       + 有效期(20:26) + 校验(26) + 个人号(27:42) + 校验(42)
    number = l2[0:9].rstrip("<")
    nat = l2[10:13].rstrip("<")
    dob = _mrz_date(l2[13:19])
    expiry = _mrz_date(l2[20:26])
    personal = l2[27:42].rstrip("<")

    checks = {
        "number": _mrz_check_digit(l2[0:9]) == l2[9],
        "dob": _mrz_check_digit(l2[13:19]) == l2[19],
        "expiry": _mrz_check_digit(l2[20:26]) == l2[26],
        "personal": _mrz_check_digit(l2[27:42]) == l2[42],
    }
    ok = all(checks.values()) and bool(number) and bool(name)

    return {
        "ok": ok,
        "number": number,
        "name": name,
        "dob": dob,
        "expiry": expiry,
        "nationality": nat,
        "checks": checks,
    }

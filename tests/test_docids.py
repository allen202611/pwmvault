# -*- coding: utf-8 -*-
"""证件号码校验器自测。

跑法：
    cd D:\\PwmVault\\repo
    $env:PYTHONPATH='D:\\PwmVault\\repo\\PwmVault'
    & C:\\Users\\13069\\AppData\\Local\\Programs\\Python\\Python312\\python.exe tests\\test_docids.py
"""
from __future__ import annotations

import sys

sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")

from pwm import docids as d  # noqa: E402

PASS = 0
FAIL = 0
FAILED: list[str] = []
# 每个 kind 的正例 / 反例条数（供交付汇报核对）
POS: dict[str, int] = {}
NEG: dict[str, int] = {}


def check(name: str, cond: bool, extra: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        FAILED.append(name)
        print(f"  ✗ {name} {extra}")


def expect_ok(kind: str, value: str, label: str = "") -> None:
    ok, reason = d.check(kind, value)
    POS[kind] = POS.get(kind, 0) + 1
    check(f"[{kind}] 正例 {label or value} 通过", ok, f"原因={reason!r}")


def expect_warn(kind: str, value: str, want_reason: str, label: str = "") -> None:
    ok, reason = d.check(kind, value)
    POS[kind] = POS.get(kind, 0) + 1
    check(f"[{kind}] 警告例 {label or value} 放行且带提示",
          ok and want_reason in reason, f"ok={ok} reason={reason!r}")


def expect_bad(kind: str, value: str, label: str = "") -> None:
    ok, reason = d.check(kind, value)
    NEG[kind] = NEG.get(kind, 0) + 1
    check(f"[{kind}] 反例 {label or value} 被拒", not ok and bool(reason),
          f"ok={ok} reason={reason!r}")


# --------------------------------------------------------------------------
# 自洽样本生成（复用模块内权重表，避免测试里另抄一套算法）
# --------------------------------------------------------------------------

def _cn_id_valid(body17: str) -> str:
    chk = d._CN_ID_CHECK[
        sum(int(body17[i]) * d._CN_ID_WEIGHTS[i] for i in range(17)) % 11
    ]
    return body17 + chk


def _uscc_valid(body17: str) -> str:
    total = sum(d._USCC_CHARS.index(body17[i]) * d._USCC_WEIGHTS[i] for i in range(17))
    return body17 + d._USCC_CHARS[(31 - total % 31) % 31]


def _tw_id_valid(letter: str, first8: str) -> str:
    v = d._TW_ID_LETTERS[letter]
    total = v // 10 + (v % 10) * 9
    w = [8, 7, 6, 5, 4, 3, 2, 1]
    for i in range(8):
        total += int(first8[i]) * w[i]
    return letter + first8 + str((10 - total % 10) % 10)


def _hk_id_valid(letters: str, digits6: str) -> str:
    if len(letters) == 1:
        v = ord(letters) - 55
        seq = [v // 10, v % 10] + [int(x) for x in digits6]
    else:
        seq = [ord(letters[0]) - 55, ord(letters[1]) - 55] + [int(x) for x in digits6]
    w = [9, 8, 7, 6, 5, 4, 3, 2]
    total = sum(a * b for a, b in zip(seq, w))
    chk = (11 - total % 11) % 11
    return letters + digits6 + ("A" if chk == 10 else str(chk))


def _sin_valid(first8: str) -> str:
    seq = [int(x) for x in first8] + [0]
    total = 0
    for i, x in enumerate(reversed(seq)):
        if i % 2 == 1:
            x *= 2
            if x > 9:
                x -= 9
        total += x
    return first8 + str((10 - total % 10) % 10)


def _iban_valid(country: str, bban: str) -> str:
    body = country + "00" + bban
    rearr = body[4:] + body[:4]
    num = "".join(str(ord(c) - 55) if c.isalpha() else c for c in rearr)
    chk = 98 - int(num) % 97
    return country + f"{chk:02d}" + bban


def _ubn_valid(first7: str) -> str:
    digits = list(first7) + ["0"]

    def _ds(n: int) -> int:
        return sum(int(c) for c in str(n))

    total = sum(_ds(int(a) * b) for a, b in zip(digits, d._TW_UBN_WEIGHTS))
    digits[7] = str((5 - total % 5) % 5)
    return "".join(digits)


# --------------------------------------------------------------------------
# 1) 大陆居民身份证
# --------------------------------------------------------------------------
print("\n[1] 大陆居民身份证 cn_id")
id1 = _cn_id_valid("11010119900307775")
id2 = _cn_id_valid("31011019850722441")
id3 = _cn_id_valid("44030519761205221")
expect_ok("cn_id", id1, "北京 1990 年生")
expect_ok("cn_id", id2, "上海 1985 年生")
expect_ok("cn_id", id3, "深圳 1976 年生")
expect_bad("cn_id", id1[:-1] + ("0" if id1[-1] != "0" else "1"), "末位校验位改错")
expect_bad("cn_id", "11010119900307775", "少一位（17 位）")
expect_bad("cn_id", "110101189903077758", "出生年份 1899 越界")
expect_bad("cn_id", "110101199013077758", "月份 13 非法")
expect_bad("cn_id", "110101199003077758"[:15], "15 位老号，提示按 18 位填写")

# --------------------------------------------------------------------------
# 2) 统一社会信用代码
# --------------------------------------------------------------------------
print("\n[2] 统一社会信用代码 uscc")
u1 = _uscc_valid("91310115MA1K3QP21")
u2 = _uscc_valid("91440300MA5EX8XY3")
u3 = _uscc_valid("91110108MA01ABCD2")
expect_ok("uscc", u1, "上海企业")
expect_ok("uscc", u2, "深圳企业")
expect_ok("uscc", u3, "北京企业")
expect_bad("uscc", u1[:-1] + ("0" if u1[-1] != "0" else "1"), "末位校验位改错")
expect_bad("uscc", "91310115MA1K3QP21I", "含禁用字母 I")
expect_bad("uscc", "91310115MA1K3QP21O", "含禁用字母 O")
expect_bad("uscc", u1[:17], "少一位（17 位）")

# --------------------------------------------------------------------------
# 3) 中国普通护照
# --------------------------------------------------------------------------
print("\n[3] 中国普通护照 cn_passport")
expect_ok("cn_passport", "E12345678", "E 开头现代护照")
expect_ok("cn_passport", "G12345678", "G 开头现代护照")
expect_warn("cn_passport", "D12345678", "老式护照号", "D 开头老式护照")
expect_bad("cn_passport", "X12345678", "非法首字母 X")
expect_bad("cn_passport", "E1234567", "只有 7 位数字")
expect_bad("cn_passport", "EG1234567", "两位字母")

# --------------------------------------------------------------------------
# 4) 驾驶证档案编号
# --------------------------------------------------------------------------
print("\n[4] 驾驶证档案编号 cn_driver_no")
expect_ok("cn_driver_no", "110101123456")
expect_ok("cn_driver_no", "310110654321")
expect_ok("cn_driver_no", "440305112233")
expect_bad("cn_driver_no", "11010112345", "11 位")
expect_bad("cn_driver_no", "1101011234567", "13 位")
expect_bad("cn_driver_no", "11010112345A", "含字母")

# --------------------------------------------------------------------------
# 5) 行驶证证号
# --------------------------------------------------------------------------
print("\n[5] 行驶证证号 cn_vehicle_no")
expect_ok("cn_vehicle_no", "京A12345")
expect_ok("cn_vehicle_no", "沪B654321")
expect_ok("cn_vehicle_no", "粤C123456")
expect_bad("cn_vehicle_no", "1A12345", "首字符不是汉字")
expect_bad("cn_vehicle_no", "京123456", "第二位不是字母")
expect_bad("cn_vehicle_no", "京AA12345", "第二位后直接跟字母")

# --------------------------------------------------------------------------
# 6) 台湾身分證
# --------------------------------------------------------------------------
print("\n[6] 台湾身分證 tw_id")
t1 = _tw_id_valid("A", "12345678")
t2 = _tw_id_valid("B", "98765432")
t3 = _tw_id_valid("C", "55555555")
expect_ok("tw_id", t1, "A 开头")
expect_ok("tw_id", t2, "B 开头")
expect_ok("tw_id", t3, "C 开头")
expect_bad("tw_id", t1[:-1] + ("0" if t1[-1] != "0" else "1"), "末位校验位改错")
expect_bad("tw_id", "A12345678", "只有 8 位数字")
expect_bad("tw_id", "1123456789", "首字符不是字母")

# --------------------------------------------------------------------------
# 7) 台灣統一編號
# --------------------------------------------------------------------------
print("\n[7] 台灣統一編號 tw_ubn")
b1 = _ubn_valid("1234567")
b2 = _ubn_valid("9876543")
b3 = _ubn_valid("0401503")
expect_ok("tw_ubn", b1)
expect_ok("tw_ubn", b2)
expect_ok("tw_ubn", b3)
expect_bad("tw_ubn", b1[:-1] + ("0" if b1[-1] != "0" else "1"), "末位改错")
expect_bad("tw_ubn", "1234567", "7 位")
expect_bad("tw_ubn", "123456789", "9 位")

# --------------------------------------------------------------------------
# 8) 香港身份證
# --------------------------------------------------------------------------
print("\n[8] 香港身份證 hk_id")
h1 = _hk_id_valid("A", "123456")
h2 = _hk_id_valid("AB", "654321")
h3 = _hk_id_valid("K", "998877")
expect_ok("hk_id", h1, "单字母")
expect_ok("hk_id", h2, "双字母")
expect_ok("hk_id", h3, "K 开头单字母")
expect_bad("hk_id", h1[:-1] + ("0" if h1[-1] not in "0" else "1"), "校验字符改错")
expect_bad("hk_id", "A123456", "缺校验字符")
expect_bad("hk_id", "AA1234567", "7 位数字")

# --------------------------------------------------------------------------
# 9) 澳门身份證
# --------------------------------------------------------------------------
print("\n[9] 澳门身份證 mo_id")
expect_ok("mo_id", "11234567")
expect_ok("mo_id", "51234567")
expect_ok("mo_id", "71234567")
expect_bad("mo_id", "21234567", "前缀 2 非法")
expect_bad("mo_id", "1123456", "7 位")
expect_bad("mo_id", "112345678", "9 位")

# --------------------------------------------------------------------------
# 10) 回鄉證
# --------------------------------------------------------------------------
print("\n[10] 回鄉證 hk_mainland_pass")
expect_ok("hk_mainland_pass", "H12345678")
expect_ok("hk_mainland_pass", "M123456789")
expect_ok("hk_mainland_pass", "H1234567891")
expect_bad("hk_mainland_pass", "X12345678", "非法首字母")
expect_bad("hk_mainland_pass", "H1234567", "7 位数字")
expect_bad("hk_mainland_pass", "H12345678912", "11 位数字")

# --------------------------------------------------------------------------
# 11) IBAN
# --------------------------------------------------------------------------
print("\n[11] IBAN")
ib1 = _iban_valid("DE", "123456789012345678")
ib2 = _iban_valid("GB", "123456123456789012")
ib3 = _iban_valid("FR", "12345678901234567890123")
expect_ok("iban", ib1, "德国 IBAN")
expect_ok("iban", ib2, "英国 IBAN")
expect_ok("iban", ib3, "法国 IBAN")
tampered = ib1[:4] + ("0" if ib1[4] != "0" else "1") + ib1[5:]
expect_bad("iban", tampered, "改一位数字")
expect_bad("iban", "DE12345678901234567", "德国 IBAN 长度不足")
expect_bad("iban", "DE4312345678901234567X", "校验位不通过")

# --------------------------------------------------------------------------
# 12) 美国 SSN
# --------------------------------------------------------------------------
print("\n[12] 美国 SSN us_ssn")
expect_ok("us_ssn", "123-45-6789")
expect_ok("us_ssn", "123456789")
expect_ok("us_ssn", "321-54-9876")
expect_bad("us_ssn", "000-12-1234", "区号 000")
expect_bad("us_ssn", "666-12-1234", "区号 666")
expect_bad("us_ssn", "900-12-1234", "区号 9xx")
expect_bad("us_ssn", "123-00-1234", "组号 00")
expect_bad("us_ssn", "123-45-0000", "序号 0000")

# --------------------------------------------------------------------------
# 13) 美国 EIN / ITIN / Medicare / A-Number
# --------------------------------------------------------------------------
print("\n[13] 美国其它证件")
expect_ok("us_ein", "12-3456789")
expect_ok("us_ein", "123456789")
expect_ok("us_ein", "98-7654321")
expect_bad("us_ein", "12-345678", "8 位")
expect_bad("us_ein", "1234567891", "10 位")
expect_bad("us_ein", "12-345678A", "含字母")

expect_ok("us_itin", "912-73-4567")
expect_ok("us_itin", "987765432")
expect_ok("us_itin", "955-77-0001")
expect_bad("us_itin", "912-63-4567", "第二位段不是 7")
expect_bad("us_itin", "812-73-4567", "不是 9 开头")
expect_bad("us_itin", "91273456", "8 位")

expect_ok("us_medicare", "1A1234B567")
expect_ok("us_medicare", "2B9876C543D")
expect_ok("us_medicare", "3C1111A222")
expect_bad("us_medicare", "1A123456789", "缺中段字母")
expect_bad("us_medicare", "112345B6789", "第二位不是字母")
expect_bad("us_medicare", "A1234B56789", "首位不是数字")

expect_ok("a_number", "A12345678")
expect_ok("a_number", "A-123456789")
expect_ok("a_number", "123456789")
expect_bad("a_number", "A1234567", "7 位数字")
expect_bad("a_number", "A1234567890", "10 位数字")
expect_bad("a_number", "B12345678", "前缀 B")

# --------------------------------------------------------------------------
# 14) 英国 NI Number / 英国护照
# --------------------------------------------------------------------------
print("\n[14] 英国证件")
expect_ok("uk_nino", "AB123456C")
expect_ok("uk_nino", "CD654321D")
expect_ok("uk_nino", "EH123456A")
expect_bad("uk_nino", "BG123456A", "禁用前缀 BG")
expect_bad("uk_nino", "GB123456A", "禁用前缀 GB")
expect_bad("uk_nino", "ZZ123456A", "禁用前缀 ZZ")
expect_bad("uk_nino", "AB123456E", "末位超出 A~D")
expect_bad("uk_nino", "AB12345", "长度不足")

expect_ok("uk_passport", "123456789")
expect_ok("uk_passport", "987654321")
expect_ok("uk_passport", "111222333")
expect_bad("uk_passport", "12345678", "8 位")
expect_bad("uk_passport", "1234567891", "10 位")
expect_bad("uk_passport", "12345678A", "含字母")

# --------------------------------------------------------------------------
# 15) 加拿大 SIN（Luhn）
# --------------------------------------------------------------------------
print("\n[15] 加拿大 SIN ca_sin")
s1 = _sin_valid("12345678")
s2 = _sin_valid("98765432")
s3 = _sin_valid("55555555")
expect_ok("ca_sin", s1)
expect_ok("ca_sin", s2)
expect_ok("ca_sin", s3)
expect_bad("ca_sin", s1[:-1] + ("0" if s1[-1] != "0" else "1"), "改一位校验位")
expect_bad("ca_sin", "12345678", "8 位")
expect_bad("ca_sin", "12345678A", "含字母")

# --------------------------------------------------------------------------
# 16) 欧洲证件（宽松）
# --------------------------------------------------------------------------
print("\n[16] 欧洲证件")
expect_ok("eu_personal_id", "X123456789")
expect_ok("eu_personal_id", "123456")
expect_ok("eu_personal_id", "ABCDEFGHIJKLMNOPQRST")
expect_bad("eu_personal_id", "ABC", "长度 3 不足")
expect_bad("eu_personal_id", "A" * 21, "长度 21 超限")
expect_bad("eu_personal_id", "AB-123", "含横线")

expect_ok("eu_vat", "DE123456789")
expect_ok("eu_vat", "GB1234561234")
expect_ok("eu_vat", "FR123456789012")
expect_bad("eu_vat", "D123456789", "国家码只有 1 位")
expect_bad("eu_vat", "DE1234567", "主体 7 位不足")
expect_bad("eu_vat", "DE" + "1" * 13, "主体 13 位超限")

expect_ok("eu_ehic", "12345678901234567890")
expect_ok("eu_ehic", "98765432109876543210")
expect_ok("eu_ehic", "11111111112222222222")
expect_bad("eu_ehic", "1234567890123456789", "19 位")
expect_bad("eu_ehic", "123456789012345678901", "21 位")
expect_bad("eu_ehic", "1234567890123456789A", "含字母")

# --------------------------------------------------------------------------
# 17) 通用条目
# --------------------------------------------------------------------------
print("\n[17] 通用 generic")
expect_ok("generic", "abc123")
expect_ok("generic", "Hello World")
expect_ok("generic", "测试条目")
expect_bad("generic", "", "空串")
expect_bad("generic", "ab", "长度 2 不足")
expect_bad("generic", "a" * 41, "长度 41 超限")

# --------------------------------------------------------------------------
# 18) normalize / 打码
# --------------------------------------------------------------------------
print("\n[18] normalize 与打码")
check("全角转半角 + 去空格横线 + 大写",
      d.normalize("cn_id", " １１０１０１１９９００３０７７７５-8 ").upper()
      == d.normalize("cn_id", "110101199003077758"))
check("normalize 小写 x 归一大写", d.normalize("cn_id", "11010119900307775x")[-1] == "X")
check("mask_last4 分组打码",
      d.mask_last4("1234567890123456") == "**** **** **** 3456")
check("mask_last4 不足 4 位原样保留", d.mask_last4("123") == "123")
check("mask_all 全打码", d.mask_all("123456") == "******")
check("mask_all 保留末 2 位", d.mask_all("123456", keep=2) == "****56")
check("mask_all keep 超过长度原样", d.mask_all("123", keep=5) == "123")

# --------------------------------------------------------------------------
# 19) parse_date_any
# --------------------------------------------------------------------------
print("\n[19] parse_date_any")
check("MM/YY", d.parse_date_any("03/28") == "03/28")
check("MM/YYYY", d.parse_date_any("03/2028") == "03/2028")
check("YYYY-MM-DD", d.parse_date_any("2026-03-07") == "2026-03-07")
check("YYYY/MM/DD", d.parse_date_any("2026/03/07") == "2026-03-07")
check("YYYY.MM.DD", d.parse_date_any("2026.03.07") == "2026-03-07")
check("长期", d.parse_date_any("长期") == "长期")
check("非法日期 13 月", d.parse_date_any("2026-13-07") == "")
check("非法日期 40 日", d.parse_date_any("2026-02-30") == "")
check("非法月份 13/28", d.parse_date_any("13/28") == "")
check("乱码返回空串", d.parse_date_any("abc") == "")

# --------------------------------------------------------------------------
# 20) MRZ TD3（虚构护照，校验位自洽）
# --------------------------------------------------------------------------
print("\n[20] MRZ TD3")
name_field = "ERIKSSON<<ANNA<MARIA".ljust(39, "<")
l1 = "P<UTO" + name_field
number = "L898902C3"
nat = "UTO"
dob, exp = "740812", "960520"
personal = "123456789012345"
l2 = (number + d._mrz_check_digit(number) + nat + dob + d._mrz_check_digit(dob)
      + exp + d._mrz_check_digit(exp) + personal + d._mrz_check_digit(personal) + "<")
check("两行均为 44 字符", len(l1) == 44 and len(l2) == 44)

mrz = d.mrz_td3([l1, l2])
check("MRZ 整体通过", mrz["ok"] is True, str(mrz))
check("MRZ 解析号码", mrz["number"] == "L898902C3", mrz["number"])
check("MRZ 解析姓名", mrz["name"] == "ERIKSSON ANNA MARIA", mrz["name"])
check("MRZ 解析出生日期", mrz["dob"] == "1974-08-12", mrz["dob"])
check("MRZ 解析有效期", mrz["expiry"] == "1996-05-20", mrz["expiry"])
check("MRZ 解析国籍", mrz["nationality"] == "UTO", mrz["nationality"])
check("MRZ 四项校验位全 True", all(mrz["checks"].values()), str(mrz["checks"]))

# 改掉号码校验位 → checks.number 变 False、整体不通过
l2_bad = l2[:9] + ("0" if l2[9] != "0" else "1") + l2[10:]
mrz_bad = d.mrz_td3([l1, l2_bad])
check("篡改号码校验位后 checks.number=False", mrz_bad["checks"]["number"] is False)
check("篡改后整体 ok=False", mrz_bad["ok"] is False)
check("行数不对返回 {ok: False}", d.mrz_td3([l1]) == {"ok": False})
check("长度不对返回 {ok: False}", d.mrz_td3(["X" * 40, l2]) == {"ok": False})

# --------------------------------------------------------------------------
# 汇总
# --------------------------------------------------------------------------
print("\n各 kind 用例条数：")
for kind in sorted(set(POS) | set(NEG)):
    print(f"  {kind}: 正例 {POS.get(kind, 0)}，反例 {NEG.get(kind, 0)}")

print(f"\n通过 {PASS} 项，失败 {FAIL} 项")
if FAILED:
    print("失败项：" + "、".join(FAILED))
    sys.exit(1)

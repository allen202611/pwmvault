"""OCR 规则抽取：tests_ui/test_ocr_rules.py

覆盖：
    1  cn_id：18 位号码（带空格 / 全角）、姓名、签发机关、有效期限
    2  cn_passport：两行 44 字符 MRZ（校验位自洽的虚构数据）→ number/name/dob/expiry
    3  cn_driver / tw_id（民国年转公历）/ hk_id / us_ssn / iban / card / eu_dl
       各至少 1 组正例 + 1 组"文本里没有该字段"的空结果反例
    4  guess 标记：强正则命中 guess=False；启发式命中 guess=True
    5  available() 在本机没装 winrt 时返回 (False, 含"不支持"的中文原因)，不抛异常
    6  lang_en_ocr.EN 覆盖模块里用到的所有中文原因

只用合成 OCR 文本，不需要 winrt、不需要真图、不联网。

用法：
    cd D:\\PwmVault\\repo
    $env:QT_QPA_PLATFORM='offscreen'; $env:PYTHONPATH='D:\\PwmVault\\repo\\app;D:\\PwmVault\\repo\\PwmVault'
    & C:\\Users\\13069\\AppData\\Local\\Programs\\Python\\Python312\\python.exe tests_ui\\test_ocr_rules.py
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "PwmVault"))

import ocr_extract          # noqa: E402
import lang_en_ocr          # noqa: E402

ok = 0
bad = []


def check(cond, what):
    global ok
    if cond:
        ok += 1
    else:
        bad.append(what)
        print("FAIL", what)


# ---------------------------------------------------------------- available()
avail, reason = ocr_extract.available()
check(isinstance(avail, bool), "available 返回布尔值")
check(isinstance(reason, str),
      f"available 的原因总是字符串（实际 avail={avail}, reason={reason!r}）")
check((avail and reason == "") or (not avail and bool(reason)),
      f"能用时原因为空、不能用时给中文原因（实际 avail={avail}, reason={reason!r}）")

# 缺 WinRT 的降级路径：把导入函数打成必抛，断言不崩且给中文原因
_saved = ocr_extract._winrt_import
_saved_state = (ocr_extract._AVAIL, ocr_extract._engine)


def _boom(_name):
    raise ImportError("winrt 不在")


ocr_extract._winrt_import = _boom
ocr_extract._AVAIL = None
ocr_extract._engine = None
deg, deg_reason = ocr_extract.available()
check(deg is False and "不支持" in deg_reason,
      f"模拟缺 WinRT 时降级为 (False, 含'不支持'的中文原因)（实际 {deg}, {deg_reason!r}）")
d_lines, d_err = ocr_extract.recognize(b"\x89PNG\r\n")
check(d_lines == [] and "不支持" in d_err, "降级时识别直接返回空 + 原因，不抛异常")
ocr_extract._winrt_import = _saved
ocr_extract._AVAIL, ocr_extract._engine = _saved_state

# 空字节识别：不依赖 winrt 路径也要能安全返回
lines, err = ocr_extract.recognize(b"")
check(lines == [] and bool(err), "空字节识别返回空列表 + 中文原因")

# ---------------------------------------------------------------- cn_id
cn_id_lines = [
    "中华人民共和国居民身份证",
    "张建国",
    "1101 0119 9003 0712 33",
    "北京市公安局朝阳分局",
    "2015.05.20-2035.05.20",
    "性别 男",
    "民族 汉",
    "住址 北京市朝阳区朝阳路 1 号",
]
r = ocr_extract.extract("cn_id", cn_id_lines)
check(r.get("number", {}).get("value") == "110101199003071233", "身份证号抓到（带空格规范化）")
check(r.get("holder", {}).get("value") == "张建国", "身份证姓名抓到")
check("公安局" in r.get("issuer", {}).get("value", ""), "签发机关抓到")
# 有效期已改为拆成两项：issueDate=签发日、expiry=到期日，统一 ISO 格式
check(r.get("issueDate", {}).get("value") == "2015-05-20", "有效期限：签发日拆出")
check(r.get("expiry", {}).get("value") == "2035-05-20", "有效期限：到期日拆出")
check(r.get("number", {}).get("guess") is False, "身份证号强正则 + 校验通过 guess=False")

# 全角数字也能规范化
r2 = ocr_extract.extract("cn_id", ["１１０１０１１９９００３０７１２３３", "李梅"])
check(r2.get("number", {}).get("value") == "110101199003071233", "全角数字规范化后抓到")
check(r2.get("holder", {}).get("value") == "李梅", "全角场景姓名抓到")

# ---------------------------------------------------------------- cn_passport MRZ
def _check_digit(chars: str) -> str:
    """TD3 校验位：权重 7,3,1 循环；A=10…Z=35。"""
    weights = (7, 3, 1)
    total = 0
    for i, ch in enumerate(chars):
        d = int(ch) if ch.isdigit() else ord(ch) - ord("A") + 10
        total += d * weights[i % 3]
    return str(total % 10)


_p_num = "E12345678"
_p_birth = "900101"
_p_exp = "350101"
_line1 = ("P<CHESURNAME<<GIVEN" + "<" * 44)[:44]
_line2 = (_p_num + _check_digit(_p_num) + "CHN" + _p_birth + _check_digit(_p_birth)
          + _p_exp + _check_digit(_p_exp) + "<" * 17)[:44]
check(len(_line1) == 44 and len(_line2) == 44, "合成 MRZ 两行各 44 字符")

r = ocr_extract.extract("cn_passport", [_line1, _line2])
check(r.get("number", {}).get("value") == _p_num, "护照号从 MRZ 抓到")
check("SURNAME" in r.get("holder", {}).get("value", "")
      and "GIVEN" in r.get("holder", {}).get("value", ""), "MRZ 姓名抓到")
check(r.get("birth", {}).get("value") == "1990-01-01", "MRZ 出生日期抓到")
check(r.get("expiry", {}).get("value") == "2035-01-01", "MRZ 有效期抓到")
check("P<" in r.get("mrz", {}).get("value", ""), "MRZ 原文保留在 mrz 字段")

# ---------------------------------------------------------------- cn_driver
r = ocr_extract.extract("cn_driver", [
    "中华人民共和国机动车驾驶证",
    "李雷",
    "证号 110101199003071234",
    "准驾车型 C1",
    "有效期限 2015.05.20-2035.05.20",
])
check(r.get("number", {}).get("value") == "110101199003071234", "驾驶证号抓到")
check(r.get("category", {}).get("value") == "C1", "准驾车型抓到")
check(r.get("holder", {}).get("value") == "李雷", "驾驶证姓名抓到")
check(r.get("expiry", {}).get("value") == "2015.05.20-2035.05.20", "驾驶证有效期抓到")

# ---------------------------------------------------------------- tw_id（民国年 → 公历）
r = ocr_extract.extract("tw_id", ["王小明", "身分證號 A123456789", "出生日期 110/03/05"])
check(r.get("number", {}).get("value") == "A123456789", "台湾身份证号抓到")
check(r.get("birth", {}).get("value") == "2021-03-05", "民国 110 年转公历 2021 年")
check(r.get("holder", {}).get("value") == "王小明", "台湾证姓名抓到")

# ---------------------------------------------------------------- hk_id
r = ocr_extract.extract("hk_id", ["张明", "A123456(2)"])
check(r.get("number", {}).get("value") == "A123456(2)", "香港身份证号抓到")

# ---------------------------------------------------------------- us_ssn
r = ocr_extract.extract("us_ssn", ["John Doe", "123-45-6789"])
check(r.get("number", {}).get("value") == "123-45-6789", "SSN 抓到")

# ---------------------------------------------------------------- iban
r = ocr_extract.extract("iban", ["DE89370400440532013000"])
check(r.get("number", {}).get("value") == "DE89370400440532013000", "IBAN 抓到")

# ---------------------------------------------------------------- card
r = ocr_extract.extract("card", ["6222 0212 3456 7890", "08/28", "ZHANG SAN"])
check(r.get("number", {}).get("value") == "6222021234567890", "卡号抓到（去空格）")
check(r.get("expiry", {}).get("value") == "08/28", "卡有效期抓到")
check(r.get("holder", {}).get("value") == "ZHANG SAN", "持卡人抓到")
check(r.get("holder", {}).get("guess") is True, "持卡人全大写行是启发式 guess=True")

# ---------------------------------------------------------------- eu_dl
r = ocr_extract.extract("eu_dl", ["Driver licence", "Categories: A1 B"])
check(r.get("category", {}).get("value") == "A1 B", "欧盟准驾车型抓到")

# ---------------------------------------------------------------- cn_vehicle
r = ocr_extract.extract("cn_vehicle", ["京A12345", "LFV2A21K7X1234567", "注册日期 2018.06.01"])
check(r.get("plate", {}).get("value") == "京A12345", "车牌抓到")
check(r.get("vin", {}).get("value") == "LFV2A21K7X1234567", "车架号抓到")
check(r.get("issueDate", {}).get("value") == "2018.06.01", "注册日期抓到")

# ---------------------------------------------------------------- mo_id / tw_nhi
r = ocr_extract.extract("mo_id", ["1523456(8)"])
check(r.get("number", {}).get("value") == "1523456(8)", "澳门身份证号抓到")

r = ocr_extract.extract("tw_nhi", ["陳大文", "健保卡 123456789012"])
check(r.get("number", {}).get("value") == "123456789012", "健保卡号抓到")
check(r.get("holder", {}).get("value") == "陳大文", "健保卡姓名抓到")

# ---------------------------------------------------------------- 反例：空结果
empty_lines = ["普通说明文字一段", "这里面没有任何证件号码"]
for t in ["cn_driver", "tw_id", "hk_id", "us_ssn", "iban", "card", "eu_dl",
          "cn_vehicle", "mo_id", "tw_nhi"]:
    r = ocr_extract.extract(t, empty_lines)
    check(r == {}, f"{t} 文本里没有该字段时返回空结果")

# ---------------------------------------------------------------- 启发式 guess=True
r = ocr_extract.extract("us_dl", ["DL 123456789"])
check(r.get("number", {}).get("guess") is True, "US 驾照号启发式 guess=True")
r = ocr_extract.extract("eu_id", ["ID 1234567890"])
check(r.get("number", {}).get("guess") is True, "EU 身份证号启发式 guess=True")

# ---------------------------------------------------------------- 兜底不炸
check(ocr_extract.extract("cn_id", []) == {}, "空列表返回 {}")
r = ocr_extract.extract("some_unknown_type", ["12345"])
check(isinstance(r, dict), "未知类型回退 generic 不抛异常")
for _k, v in r.items():
    check("value" in v and "guess" in v and isinstance(v["guess"], bool), "返回项结构正确")

# ---------------------------------------------------------------- 文案表覆盖
REASONS = [
    "本机不支持自动识别，可手动填",
    "图片数据为空",
    "识别失败",
    "未识别到文字",
]
for s in REASONS:
    check(s in lang_en_ocr.EN, f"lang_en_ocr.EN 覆盖：{s}")
check("本机不支持自动识别，可手动填" in lang_en_ocr.EN, "必含 OCR 不可用提示原文")
check(isinstance(lang_en_ocr.RULES, list) and isinstance(lang_en_ocr.SUBS, list),
      "RULES / SUBS 是列表")

print(f"\n通过 {ok} 项，失败 {len(bad)} 项")
for b in bad:
    print("  -", b)
sys.exit(0 if not bad else 1)

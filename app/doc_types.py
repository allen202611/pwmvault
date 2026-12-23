"""证件类型目录：字段模板 / 掩码 / 校验 / 搜索口径，一处定义、各屏共用。

设计取舍：
    条目落到库里只存两样东西——`entry["template"]`（类型 id）和
    `entry["doc"]`（{字段key: 值}）。字段模板不落库，改模板不用迁数据。
    登录 / 笔记 / 银行卡沿用老结构（entry["card"] 与既有顶层字段），
    这里只是把它们也纳入同一套"类型 → 字段"视图，避免两套代码打架。

    文案不走 i18n 词典（那套是"中文原文 → 英文"的整句替换），
    证件名和字段名太多，直接在这里给 zh / en 两个值，按当前语言取。
"""
from __future__ import annotations

SETS = ("auto", "cn", "tw", "intl")
SET_OPTIONS = [
    ("auto", "跟随语言"),
    ("cn", "中国大陆"),
    ("tw", "台湾地区"),
    ("intl", "国际"),
]

# 证件集说明（设置页第二行小字用）
SET_HINT = {
    "auto": "中文界面列大陆 + 台湾 + 港澳，英文界面列国际证件",
    "cn": "只列中国大陆与港澳证件",
    "tw": "只列台湾地区证件",
    "intl": "只列美国 / 欧洲 / 国际证件",
}

US_STATES = [
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS",
    "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV",
    "WI", "WY", "DC",
]

DL_CATEGORIES = ["A1", "A2", "A3", "B1", "B2", "C1", "C2", "C3", "C4", "C5",
                 "C6", "D", "E", "F", "M", "N", "P"]


def F(key: str, zh: str, en: str, ph_zh: str = "", ph_en: str = "",
      kind: str = "text", secret: bool = False, check: str = "generic",
      copy: str = "full", maxlen: int = 0, options: list | None = None) -> dict:
    """一个字段的模板。

    kind    text / date / multi / select
    secret  默认掩码，点一下临时显形
    check   PwmVault/pwm/docids.py 里的校验 kind；空串表示不校验
    copy    full 复制全量 / masked 只复制掩码后 / none 不给复制
    """
    return {
        "key": key, "zh": zh, "en": en,
        "ph_zh": ph_zh or zh, "ph_en": ph_en or en,
        "kind": kind, "secret": secret, "check": check,
        "copy": copy, "maxlen": maxlen, "options": options or [],
    }


# ---------------------------------------------------------------- 字段预设
NUM = lambda check, zh="证件号码", en="Document No.", ph_zh="", ph_en="", maxlen=0: F(  # noqa: E731
    "number", zh, en, ph_zh, ph_en, secret=True, check=check, maxlen=maxlen)
HOLDER = F("holder", "姓名 / 持有人", "Name / Holder", "证件上的姓名", "Name on document",
           check="generic", maxlen=40)
BIRTH = F("birth", "出生日期", "Date of birth", "YYYY-MM-DD", "YYYY-MM-DD", kind="date")
ISSUER = F("issuer", "签发机关", "Issuer", "例：××市公安局", "e.g. Public Security Bureau")
ISSUE = F("issueDate", "签发日期", "Issued on", "YYYY-MM-DD", "YYYY-MM-DD", kind="date")
EXP = F("expiry", "有效期至", "Expires on", "YYYY-MM-DD，长期就写 长期",
        "YYYY-MM-DD, or never", kind="date")
NOTES = F("notes", "备注", "Notes", "放一句提醒，别放密码", "A reminder, never a password",
          kind="multi")
TAGS = F("tags", "标签", "Tags", "逗号分隔，例：工作, 常用", "Comma separated, e.g. work, personal")
ADDRESS = F("address", "地址", "Address", "证件上的地址", "Address on document", kind="multi")
CATEGORY = F("category", "准驾车型", "Categories", "例：C1", "e.g. C1", maxlen=20)
STATESEL = F("state", "州", "State", "选一个州", "Pick a state", kind="select",
             options=US_STATES, check="")
PARTNER = F("partner", "配偶", "Spouse", "配偶姓名", "Spouse name", check="generic", maxlen=40)
VIN = F("vin", "车辆识别代号", "VIN", "17 位", "17 characters", check="generic", maxlen=17)
PLATE = F("plate", "号牌号码", "Plate No.", "例：粤B12345", "e.g. CA 12345")

_T = {}


def _add(key: str, zh: str, en: str, group: str, fields: list, num: str = "number",
         holder: str = "holder", exp: str = "expiry", ocr: str = "") -> None:
    _T[key] = {
        "key": key, "zh": zh, "en": en, "group": group, "fields": fields,
        "num": num, "holder": holder, "exp": exp, "ocr": ocr or key,
    }


# ---------------------------------------------------------------- 通用三类
_add("login", "账号密码", "Login", "common", [
    F("title", "名称", "Name", "例：Notion", "e.g. Notion", check="", maxlen=60),
    F("url", "网址", "Website", "例：https://notion.so/login", "https://example.com", check=""),
    F("account", "账号", "Username", "手机号 / 邮箱 / 用户名", "Phone / email / user", check=""),
    F("password", "密码", "Password", "留空也行，点「生成」", "Optional — tap Generate",
      secret=True, check=""),
    F("totp", "两步验证密钥", "2FA secret", "可选：base32 或 otpauth:// 链接",
      "Optional: base32 or otpauth://", check=""),
    EXP, NOTES, TAGS,
], num="password", holder="account", exp="expiry", ocr="generic")

_add("note", "安全笔记", "Secure note", "common", [
    F("title", "标题", "Title", "例：路由器恢复码", "e.g. Router recovery code", check=""),
    NOTES, EXP, TAGS,
], num="", holder="title", exp="expiry", ocr="generic")

_add("card", "银行卡 / 信用卡", "Bank / Credit card", "common", [
    F("card_bank", "银行", "Bank", "例：招商银行", "e.g. Chase", check="", maxlen=40),
    F("card_number", "卡号", "Card number", "12~19 位", "12–19 digits", secret=True,
      check="card_no", maxlen=19),
    F("card_holder", "持卡人", "Cardholder", "卡片上的姓名", "Name on card",
      check="generic", maxlen=40),
    F("card_exp", "有效期", "Valid thru", "MM/YY，例：09/28", "MM/YY, e.g. 09/28",
      kind="date", check="card_exp", maxlen=7),
    F("card_cvv", "安全码", "CVV", "卡背 3~4 位", "3–4 digits", secret=True,
      check="card_cvv", copy="none", maxlen=4),
    F("card_type", "卡组织", "Network", "Visa / Mastercard / 银联", "Visa / Mastercard",
      kind="select", check="", options=["Visa", "Mastercard", "UnionPay", "Amex",
                                        "JCB", "Diners", "Other"]),
    NOTES, TAGS,
], num="card_number", holder="card_holder", exp="card_exp", ocr="card")

# ---------------------------------------------------------------- 中国大陆
_add("cn_id", "居民身份证", "Resident ID (CN)", "cn", [
    NUM("cn_id", "身份证号", "ID number", "18 位，末位可能是 X", "18 digits, may end in X", 18),
    HOLDER, BIRTH, ISSUER, ISSUE, EXP, NOTES,
], ocr="cn_id")

_add("cn_passport", "中国普通护照", "Chinese Passport", "cn", [
    NUM("cn_passport", "护照号码", "Passport No.", "E + 8 位", "E + 8 digits", 9),
    HOLDER, ISSUER, ISSUE, EXP, NOTES,
], ocr="cn_passport")

_add("cn_driver", "机动车驾驶证", "Driving Licence (CN)", "cn", [
    NUM("cn_driver_no", "档案编号", "File No.", "12 位", "12 digits", 18),
    HOLDER, BIRTH, CATEGORY, ISSUE, EXP, NOTES,
], ocr="cn_driver")

_add("cn_vehicle", "行驶证", "Vehicle Licence (CN)", "cn", [
    F("plate", "号牌号码", "Plate No.", "例：粤B12345", "e.g. 粤B12345",
      secret=True, check="cn_vehicle_no", maxlen=12),
    HOLDER, VIN, ISSUER, ISSUE, EXP, NOTES,
], num="plate", ocr="cn_vehicle")

_add("cn_social", "社保卡 / 医保卡", "Social / Health Card (CN)", "cn", [
    NUM("generic", "卡号", "Card No.", "卡面号码", "Number on card", 24),
    HOLDER, ISSUER, ISSUE, EXP, NOTES,
], ocr="cn_social")

_add("cn_hk_mo_pass", "往来港澳通行证", "HK & Macao Permit", "cn", [
    NUM("generic", "证件号码", "Permit No.", "C / W + 8 位", "C/W + 8 digits", 12),
    HOLDER, ISSUER, ISSUE, EXP, NOTES,
], ocr="cn_passport")

_add("cn_tw_pass", "往来台湾通行证", "Taiwan Permit", "cn", [
    NUM("generic", "证件号码", "Permit No.", "L / T + 8 位", "L/T + 8 digits", 12),
    HOLDER, ISSUER, ISSUE, EXP, NOTES,
], ocr="cn_passport")

_add("cn_taiwan_resident", "台胞证", "Taiwan Compatriot Permit", "cn", [
    NUM("generic", "证件号码", "Permit No.", "8 位数字", "8 digits", 12),
    HOLDER, ISSUER, ISSUE, EXP, NOTES,
], ocr="cn_passport")

_add("cn_household", "户口簿", "Household Register", "cn", [
    NUM("generic", "户号", "Register No.", "户口簿首页户号", "Household number", 20),
    F("holder", "户主", "Head of household", "户主姓名", "Head of household",
      check="generic", maxlen=40),
    ADDRESS, ISSUER, ISSUE, NOTES,
], ocr="generic")

_add("cn_degree", "学历 / 学位证书", "Degree Certificate", "cn", [
    NUM("generic", "证书编号", "Certificate No.", "证书编号", "Certificate number", 30),
    HOLDER, F("issuer", "学校", "School", "例：××大学", "e.g. Tsinghua University"),
    ISSUE, NOTES,
], ocr="generic")

_add("cn_gaokao", "高考准考证 / 成绩单", "Gaokao Ticket", "cn", [
    NUM("generic", "考生号", "Candidate No.", "14 位考生号", "14 digits", 20),
    HOLDER, ISSUER, ISSUE, NOTES,
], ocr="generic")

_add("cn_business_license", "营业执照", "Business Licence", "cn", [
    NUM("uscc", "统一社会信用代码", "USCC", "18 位", "18 characters", 18),
    F("holder", "企业名称", "Company", "营业执照上的名称", "Registered name",
      check="generic", maxlen=60),
    ISSUER, ISSUE, EXP, NOTES,
], ocr="generic")

_add("cn_property", "房产证 / 不动产权证", "Property Certificate", "cn", [
    NUM("generic", "权证号", "Certificate No.", "例：京(2019)朝阳不动产权第 0001 号",
        "Certificate number", 40),
    F("holder", "权利人", "Owner", "权利人姓名", "Owner name", check="generic", maxlen=40),
    ADDRESS, ISSUER, ISSUE, NOTES,
], ocr="generic")

_add("cn_marriage", "结婚证", "Marriage Certificate", "cn", [
    NUM("generic", "结婚证字号", "Certificate No.", "例：J110105-2019-000001",
        "Certificate number", 40),
    HOLDER, PARTNER, ISSUER, ISSUE, NOTES,
], ocr="generic")

_add("hk_id", "香港身份證", "HK Identity Card", "cn", [
    NUM("hk_id", "身份證號碼", "HKID No.", "例：A123456(3)", "e.g. A123456(3)", 12),
    HOLDER, ISSUE, EXP, ISSUER, NOTES,
], ocr="hk_id")

_add("mo_id", "澳門身份證", "Macao ID Card", "cn", [
    NUM("mo_id", "身份證號碼", "Macao ID No.", "例：1234567(8)", "e.g. 1234567(8)", 12),
    HOLDER, ISSUE, EXP, NOTES,
], ocr="mo_id")

_add("hk_mainland_pass", "港澳居民來往內地通行證（回鄉證）", "Home Return Permit", "cn", [
    NUM("hk_mainland_pass", "證件號碼", "Permit No.", "H / M + 8~10 位", "H/M + 8–10", 12),
    HOLDER, ISSUER, ISSUE, EXP, NOTES,
], ocr="hk_mainland_pass")

# ---------------------------------------------------------------- 台湾地区
_add("tw_id", "身分證", "Taiwan ID Card", "tw", [
    NUM("tw_id", "身分證字號", "ID No.", "1 字母 + 9 數字", "1 letter + 9 digits", 10),
    HOLDER, BIRTH, ISSUER, ISSUE, EXP, NOTES,
], ocr="tw_id")

_add("tw_nhi", "健保卡", "NHI Card", "tw", [
    NUM("generic", "卡號", "Card No.", "12 位數字", "12 digits", 16),
    HOLDER, ISSUER, ISSUE, EXP, NOTES,
], ocr="tw_nhi")

_add("tw_driver", "駕照", "Taiwan Driving Licence", "tw", [
    NUM("generic", "駕照號碼", "Licence No.", "駕照號碼", "Licence number", 20),
    HOLDER, F("category", "駕照種類", "Categories", "例：普通小型車", "e.g. B", maxlen=30),
    ISSUE, EXP, ISSUER, NOTES,
], ocr="tw_driver")

_add("tw_vehicle", "行照", "Vehicle Registration (TW)", "tw", [
    F("plate", "車牌號碼", "Plate No.", "例：ABC-1234", "e.g. ABC-1234",
      secret=True, check="generic", maxlen=12),
    HOLDER, VIN, ISSUE, EXP, NOTES,
], num="plate", ocr="tw_vehicle")

_add("tw_passport", "護照", "Taiwan Passport", "tw", [
    NUM("generic", "護照號碼", "Passport No.", "9 位", "9 characters", 12),
    HOLDER, ISSUER, ISSUE, EXP, NOTES,
], ocr="tw_passport")

_add("tw_arc", "居留證", "Resident Certificate", "tw", [
    NUM("generic", "統一證號", "ARC No.", "例：A812345678", "e.g. A812345678", 12),
    HOLDER, ISSUE, EXP, ISSUER, NOTES,
], ocr="generic")

_add("tw_ubn", "統一編號（公司）", "Taiwan UBN", "tw", [
    NUM("tw_ubn", "統一編號", "UBN", "8 位數字", "8 digits", 8),
    F("holder", "公司名稱", "Company", "公司名稱", "Company name", check="generic", maxlen=60),
    ISSUE, NOTES,
], ocr="generic")

# ---------------------------------------------------------------- 国际（美 / 欧 / 其他）
_add("us_passport", "护照（美国）", "Passport (US)", "intl", [
    NUM("generic", "护照号码", "Passport No.", "9 位", "9 characters", 12),
    HOLDER, ISSUER, ISSUE, EXP, NOTES,
], ocr="us_passport")

_add("us_dl", "驾照（美国）", "Driver's Licence (US)", "intl", [
    NUM("generic", "驾照号码", "DL No.", "驾照号码", "Licence number", 20),
    HOLDER, STATESEL, BIRTH, ISSUE, EXP, NOTES,
], ocr="us_dl")

_add("us_state_id", "州身份证", "State ID", "intl", [
    NUM("generic", "证件号码", "ID No.", "证件号码", "ID number", 20),
    HOLDER, STATESEL, BIRTH, ISSUE, EXP, NOTES,
], ocr="us_state_id")

_add("us_ssn", "社会安全卡", "SSN Card", "intl", [
    NUM("us_ssn", "社会安全号", "SSN", "123-45-6789", "123-45-6789", 11),
    HOLDER, NOTES,
], ocr="us_ssn")

_add("us_ein", "雇主识别号", "EIN", "intl", [
    NUM("us_ein", "EIN", "EIN", "12-3456789", "12-3456789", 10),
    F("holder", "公司 / 持有人", "Company / Holder", "公司名称", "Company name",
      check="generic", maxlen=60),
    NOTES,
], ocr="generic")

_add("us_itin", "个人纳税人识别号", "ITIN", "intl", [
    NUM("us_itin", "ITIN", "ITIN", "9xx-7x-xxxx", "9xx-7x-xxxx", 11),
    HOLDER, NOTES,
], ocr="generic")

_add("us_medicare", "联邦医疗保险卡", "Medicare Card", "intl", [
    NUM("us_medicare", "医保号", "Medicare No.", "11 位", "11 characters", 14),
    HOLDER, ISSUE, EXP, NOTES,
], ocr="us_medicare")

_add("us_green_card", "绿卡", "Green Card", "intl", [
    NUM("a_number", "外国人登记号", "A-Number", "A + 8~9 位", "A + 8–9 digits", 12),
    HOLDER, BIRTH, ISSUER, ISSUE, EXP, NOTES,
], ocr="a_number")

_add("eu_id", "欧盟 / 欧洲身份证", "EU / EEA ID Card", "intl", [
    NUM("eu_personal_id", "证件号码", "ID No.", "各国格式不同", "Country specific", 24),
    HOLDER, BIRTH, ISSUER, ISSUE, EXP, NOTES,
], ocr="eu_id")

_add("eu_dl", "欧盟驾照", "EU Driving Licence", "intl", [
    NUM("eu_personal_id", "驾照号码", "Licence No.", "各国格式不同", "Country specific", 24),
    HOLDER, F("category", "准驾车型", "Categories", "例：B, BE", "e.g. B, BE", maxlen=30),
    ISSUE, EXP, ISSUER, NOTES,
], ocr="eu_dl")

_add("eu_ehic", "欧洲医保卡", "EHIC / Health Insurance", "intl", [
    NUM("eu_ehic", "卡号", "Card No.", "20 位", "20 digits", 24),
    HOLDER, ISSUER, EXP, NOTES,
], ocr="generic")

_add("eu_residence", "居留许可 / 签证", "Residence Permit / Visa", "intl", [
    NUM("eu_personal_id", "许可号码", "Permit No.", "证件号码", "Permit number", 24),
    HOLDER, ISSUER, ISSUE, EXP, NOTES,
], ocr="eu_residence")

_add("iban", "银行账号（IBAN）", "IBAN", "intl", [
    NUM("iban", "IBAN", "IBAN", "例：DE89 3704 0044 0532 0130 00", "e.g. DE89 …", 34),
    HOLDER, F("issuer", "银行", "Bank", "开户行", "Bank name"), NOTES,
], ocr="iban")

_add("eu_vat", "增值税号", "VAT ID", "intl", [
    NUM("eu_vat", "VAT 号", "VAT No.", "例：DE123456789", "e.g. DE123456789", 16),
    F("holder", "公司 / 持有人", "Company / Holder", "公司名称", "Company name",
      check="generic", maxlen=60),
    NOTES,
], ocr="generic")

_add("uk_nino", "英国国民保险号", "UK National Insurance", "intl", [
    NUM("uk_nino", "NINO", "NINO", "例：QQ123456C", "e.g. QQ123456C", 9),
    HOLDER, NOTES,
], ocr="generic")

_add("uk_passport", "护照（英国）", "Passport (UK)", "intl", [
    NUM("uk_passport", "护照号码", "Passport No.", "9 位", "9 digits", 9),
    HOLDER, ISSUER, ISSUE, EXP, NOTES,
], ocr="uk_passport")

_add("ca_sin", "社会保险号（加拿大）", "Canada SIN", "intl", [
    NUM("ca_sin", "SIN", "SIN", "9 位", "9 digits", 9),
    HOLDER, NOTES,
], ocr="generic")

_add("intl_work", "学生证 / 员工证", "Student / Employee ID", "intl", [
    NUM("generic", "证件号码", "ID No.", "学号 / 工号", "Student / staff number", 24),
    HOLDER, F("issuer", "学校 / 公司", "School / Company", "单位名称", "Organisation"),
    ISSUE, EXP, NOTES,
], ocr="generic")


# ---------------------------------------------------------------- 查询
def get(key: str) -> dict | None:
    return _T.get(key)


def exists(key: str) -> bool:
    return key in _T


def all_types() -> list[str]:
    return list(_T.keys())


def is_doc(key: str) -> bool:
    t = _T.get(key)
    return bool(t) and t["group"] != "common"


def lang_of() -> str:
    try:
        import i18n

        return i18n.get_lang()
    except Exception:
        return "zh"


def resolve_set(idset: str = "") -> str:
    """把「跟随语言」落到具体证件集。"""
    s = str(idset or "").strip()
    if not s:
        try:
            import i18n

            s = str(i18n.get_pref("idSet", "auto") or "auto")
        except Exception:
            s = "auto"
    if s in ("cn", "tw", "intl"):
        return s
    return "cn" if lang_of() != "en" else "intl"


def visible_types(idset: str = "") -> list[str]:
    """当前该列哪些类型：通用三类永远在，其余按证件集。

    中文界面（auto→cn）额外带上台湾与港澳，因为用户要求中文口径里
    大陆 + 台湾 + 港澳都要能选；选「中国大陆」时才只留大陆 + 港澳。
    """
    lang = lang_of()
    raw = str(idset or "").strip()
    if not raw:
        try:
            import i18n

            raw = str(i18n.get_pref("idSet", "auto") or "auto")
        except Exception:
            raw = "auto"
    if raw == "auto":
        groups = {"cn", "tw"} if lang != "en" else {"intl"}
        if lang != "en":
            groups.add("cn")
    elif raw == "cn":
        groups = {"cn"}
    elif raw == "tw":
        groups = {"tw"}
    else:
        groups = {"intl"}
    out = []
    for key, t in _T.items():
        if t["group"] == "common" or t["group"] in groups:
            out.append(key)
    return out


def label(key: str, lang: str = "") -> str:
    t = _T.get(key)
    if not t:
        return key
    return t["en"] if (lang or lang_of()) == "en" else t["zh"]


def fields(key: str) -> list[dict]:
    t = _T.get(key)
    return list(t["fields"]) if t else []


def field(key: str, fkey: str) -> dict | None:
    for f in fields(key):
        if f["key"] == fkey:
            return f
    return None


def field_label(key: str, fkey: str, lang: str = "") -> str:
    f = field(key, fkey)
    if not f:
        return fkey
    return f["en"] if (lang or lang_of()) == "en" else f["zh"]


def placeholder(key: str, fkey: str, lang: str = "") -> str:
    f = field(key, fkey)
    if not f:
        return ""
    return f["ph_en"] if (lang or lang_of()) == "en" else f["ph_zh"]


def number_field(key: str) -> str:
    t = _T.get(key)
    return t["num"] if t else ""


def holder_field(key: str) -> str:
    t = _T.get(key)
    return t["holder"] if t else ""


def birth_from_number(key: str, value: str) -> str:
    """能从证件号直接推出来的出生日期；推不出给空串。

    目前只对 18 位居民身份证生效：第 7–14 位就是 YYYYMMDD。
    号码本身先过一遍校验（含校验位），认错了宁可不填，
    否则一个错号会连带写错生日。15 位老号不猜，校验层要求按 18 位填。
    """
    if key != "cn_id":
        return ""
    v = "".join(ch for ch in str(value or "") if ch.isalnum()).upper()
    if len(v) != 18:
        return ""
    try:
        from pwm import docids

        ok, _why = docids.check("cn_id", v)
        if not ok:
            return ""
    except Exception:
        # 拿不到 docids（例如脱离主程序单独跑脚本）时退回结构校验，
        # 不去猜一个校验位都不对的号
        pass
    y, m, d = v[6:10], v[10:12], v[12:14]
    if not (y.isdigit() and m.isdigit() and d.isdigit()):
        return ""
    yi, mi, di = int(y), int(m), int(d)
    if not (1900 <= yi <= 2100 and 1 <= mi <= 12 and 1 <= di <= 31):
        return ""
    return f"{y}-{m}-{d}"


def expiry_field(key: str) -> str:
    t = _T.get(key)
    return t["exp"] if t else "expiry"


def ocr_type(key: str) -> str:
    t = _T.get(key)
    return (t["ocr"] if t else "") or "generic"


def mask(key: str, fkey: str, value: str, reveal: bool = False) -> str:
    """字段的显示值：敏感项只露后 4 位，显形时给全量。"""
    v = str(value or "")
    if not v:
        return ""
    f = field(key, fkey)
    if not f:
        return v
    if reveal:
        return v
    if fkey in ("card_cvv",):
        return "••••"
    if not f["secret"]:
        return v
    try:
        from pwm import docids

        return docids.mask_last4(v)
    except Exception:
        return ("•" * max(0, len(v) - 4)) + v[-4:]


def check_value(key: str, fkey: str, value: str) -> tuple[bool, str]:
    """校验一个字段；返回 (是否通过, 原因)。空值算通过。"""
    v = str(value or "").strip()
    if not v:
        return True, ""
    f = field(key, fkey)
    if not f or not f["check"]:
        return True, ""
    kind = f["check"]
    if kind in ("card_no", "card_exp", "card_cvv"):
        import re

        if kind == "card_no":
            ok = bool(re.fullmatch(r"\d{12,19}", re.sub(r"\s+", "", v)))
            return ok, "" if ok else "卡号要写成 12~19 位数字"
        if kind == "card_exp":
            ok = bool(re.fullmatch(r"\d{2}/\d{2}", v))
            return ok, "" if ok else "有效期写成 MM/YY，例：09/28"
        ok = bool(re.fullmatch(r"\d{3,4}", v))
        return ok, "" if ok else "安全码是卡背 3~4 位数字"
    try:
        from pwm import docids

        return docids.check(kind, v)
    except Exception:
        return True, ""


def parse_date(key: str, fkey: str, value: str) -> str:
    """把日期字段规范化成 ISO；解析不了原样返回（不拦死）。"""
    v = str(value or "").strip()
    if not v:
        return ""
    f = field(key, fkey)
    if not f or f["kind"] != "date":
        return v
    try:
        from pwm import docids

        iso = docids.parse_date_any(v)
        return iso or v
    except Exception:
        return v


# 落库：entry["doc"] 的读写（银行卡与登录类走老字段，不动）
def doc_values(entry: dict) -> dict:
    if not isinstance(entry, dict):
        return {}
    t = entry.get("template") or "login"
    if t == "card":
        c = entry.get("card") or {}
        return {
            "card_bank": c.get("bank", ""), "card_number": c.get("number", ""),
            "card_holder": c.get("holder", ""), "card_exp": c.get("exp", ""),
            "card_cvv": c.get("cvv", ""), "card_type": entry.get("cardType", ""),
            "notes": entry.get("notes", ""),
            "tags": "，".join(entry.get("tags") or []),
        }
    if t in ("login", "note"):
        return {
            "title": entry.get("title", ""), "url": entry.get("url", ""),
            "account": entry.get("account", ""), "password": entry.get("password", ""),
            "totp": entry.get("totp", ""), "expiry": entry.get("expiresAt", ""),
            "notes": entry.get("notes", ""),
            "tags": "，".join(entry.get("tags") or []),
        }
    d = dict(entry.get("doc") or {})
    for f in fields(t):
        d.setdefault(f["key"], "")
    d["tags"] = "，".join(entry.get("tags") or [])
    return d


def search_text(entry: dict) -> str:
    """搜索口径：名称 / 持有人 / 号码末四位，绝不含全文号码。

    返回一段可直接 `in` 判断的小写串，调用方自己再做关键词切分。
    """
    t = (entry or {}).get("template") or "login"
    parts = [str(entry.get("title") or "")]
    vals = doc_values(entry)
    hf = holder_field(t)
    if hf:
        parts.append(str(vals.get(hf) or ""))
    nf = number_field(t)
    if nf:
        num = str(vals.get(nf) or "")
        parts.append(num[-4:] if num else "")
    parts.extend(str(x) for x in (entry.get("tags") or []))
    return " ".join(p for p in parts if p).lower()


def title_for(key: str, vals: dict, lang: str = "") -> str:
    """没填标题时，列表里显示的默认名：类型 + 持有人或末四位。"""
    lang = lang or lang_of()
    base = label(key, lang)
    hf = holder_field(key)
    nf = number_field(key)
    who = str((vals or {}).get(hf) or "").strip() if hf else ""
    num = str((vals or {}).get(nf) or "").strip() if nf else ""
    tail = who or (num[-4:] if num else "")
    return f"{base} · {tail}" if tail else base

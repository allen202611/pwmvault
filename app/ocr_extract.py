"""本机离线 OCR + 按证件类型抽字段。

设计取舍：
    - 纯字符串规则，零网络、零上传；识别只走 Windows 自带的 Windows.Media.Ocr。
    - winrt / winsdk 缺失时模块照样能 import：available() 返回 (False, 原因)，
      recognize() 不抛异常；extract() 只吃合成文本，不依赖 OCR 运行时。
    - 证件号码校验委托给 PwmVault/pwm/docids.py（check / mrz_td3 / iban），
      该模块还没写完或取不到时静默跳过校验，只按格式抓取。
    - 任何入口都不许抛异常：输入空列表 extract() 返回 {}。

字段名（通用，各类型按需填）：
    number holder issuer issueDate expiry category plate vin birth nationality address mrz
"""

from __future__ import annotations

import logging
import os
import re
import tempfile

_LOG = logging.getLogger("pwm")

# ---------------------------------------------------------------- 可选校验器
try:  # pragma: no cover - 取决于另一个模块是否已落地
    from pwm import docids as _docids
except Exception:
    _docids = None


# ---------------------------------------------------------------- 规范化 / 校验
def _norm(s: str) -> str:
    """去掉号码里的空格 / 横线 / 下划线 / 全角数字，转半角。

    docids.normalize 若可用就优先复用；不可用就走自带实现。
    """
    if not isinstance(s, str):
        return ""
    try:
        fn = getattr(_docids, "normalize", None)
        if callable(fn):
            return fn("", s)
    except Exception:
        pass
    out = []
    for ch in s:
        o = ord(ch)
        if 0xFF10 <= o <= 0xFF19:          # 全角数字 ０-９
            out.append(chr(o - 0xFEE0))
        elif ch in (" ", "\t", "\u3000", "-", "—", "–", "_"):
            continue
        else:
            out.append(ch)
    return "".join(out)


def _check(kind: str, value: str):
    """校验号码；返回 True / False / None（None = 校验器不可用，跳过）。绝不抛异常。"""
    if _docids is None:
        return None
    try:
        fn = getattr(_docids, "check", None)
        if not callable(fn):
            return None
        ok, _reason = fn(kind, value)
        return bool(ok)
    except Exception:
        return None


def _add(out: dict, field: str, value: str, score: int, guess: bool) -> None:
    """同一字段多处命中取可信度最高的：3=强正则+校验通过 2=强正则 1=启发式。"""
    value = (value or "").strip()
    if not value:
        return
    old = out.get(field)
    if old is None or score >= old.get("_score", -1):
        out[field] = {"value": value, "guess": bool(guess), "_score": score}


# ---------------------------------------------------------------- MRZ（TD3）
def _find_mrz(lines: list[str]):
    """找连续两行各 44 字符、首行以 P< 开头的 MRZ。命中返回 (line1, line2)。"""
    for i in range(len(lines) - 1):
        a = (lines[i] or "").strip()
        b = (lines[i + 1] or "").strip()
        if len(a) == 44 and len(b) == 44 and a.startswith("P<"):
            return a, b
    return None


def _mrz_date(yymmdd: str) -> str:
    """YYMMDD → YYYY-MM-DD；YY≤39 按 20xx，其余按 19xx。解析失败原样返回。"""
    try:
        yy = int(yymmdd[0:2])
        mm = int(yymmdd[2:4])
        dd = int(yymmdd[4:6])
        year = 2000 + yy if yy <= 39 else 1900 + yy
        return f"{year:04d}-{mm:02d}-{dd:02d}"
    except Exception:
        return yymmdd


def _parse_mrz(a: str, b: str, out: dict) -> None:
    """优先用 docids.mrz_td3 解析；校验通过按 3 分（强正则 + 校验通过）。

    docids 不可用时退回自带解析，按 2 分（强正则）。
    """
    res = None
    try:
        fn = getattr(_docids, "mrz_td3", None)
        if callable(fn):
            res = fn([a, b])
    except Exception:
        res = None

    if res:
        checks = res.get("checks") or {}
        core_ok = all(checks.get(k, True) for k in ("number", "dob", "expiry"))
        score = 3 if core_ok else 2
        name = (res.get("name") or "").strip()
        if name:
            _add(out, "holder", name, score, False)
        number = (res.get("number") or "").rstrip("<")
        if number:
            _add(out, "number", number, score, False)
        nat = (res.get("nationality") or "").rstrip("<")
        if nat:
            _add(out, "nationality", nat, score, False)
        if res.get("dob"):
            _add(out, "birth", res["dob"], score, False)
        if res.get("expiry"):
            _add(out, "expiry", res["expiry"], score, False)
        _add(out, "mrz", a + "\n" + b, score, False)
        return

    name_field = a[5:44]
    surname, _, given = name_field.partition("<<")
    surname = re.sub(r"<+", " ", surname).strip()
    given = re.sub(r"<+", " ", given).strip()
    name = " ".join(x for x in (surname, given) if x)
    if name:
        _add(out, "holder", name, 2, False)

    number = b[0:9].rstrip("<")
    if number:
        _add(out, "number", number, 2, False)

    nat = b[10:13].rstrip("<")
    if nat:
        _add(out, "nationality", nat, 2, False)

    _add(out, "birth", _mrz_date(b[13:19]), 2, False)
    _add(out, "expiry", _mrz_date(b[20:26]), 2, False)
    _add(out, "mrz", a + "\n" + b, 2, False)


# ---------------------------------------------------------------- 通用小helper
# OCR 把日期里的「.」认错的花样：全角点「．」、间隔号「·」、全/半角逗号「，,」、
# 顿号「、」都见过；背面那行字小，识别出来常常是「2015 ， 03 ， 07」。
_DATE_SEP = r"[.\-/·．，,、年月]"
_HANZI = re.compile(r"[一-龥]{2,4}")
_DATE_RANGE = re.compile(
    r"20\d{2}" + _DATE_SEP + r"\d{1,2}" + _DATE_SEP + r"\d{1,2}\s*[-一至~]\s*20\d{2}"
    + _DATE_SEP + r"\d{1,2}" + _DATE_SEP + r"\d{1,2}")
_DATE_SINGLE = re.compile(r"20\d{2}" + _DATE_SEP + r"\d{1,2}" + _DATE_SEP + r"\d{1,2}")


def _hanzi_name(lines: list[str], near: int):
    """号码行前 / 后（含本行）第一个 2~4 个汉字的行当姓名。"""
    for j in (near - 1, near + 1, near):
        if 0 <= j < len(lines):
            t = lines[j].strip()
            if _HANZI.fullmatch(t):
                return t
    return None


def _squeeze_hanzi(s: str) -> str:
    """OCR 会把中文按字切块输出：「签 发 机 关」「有 效 期 限」。

    汉字之间的空格一律挤掉，否则「签发机关」这类标签一个字都匹配不上；
    数字之间的空格保留，日期还靠它分栏。
    """
    return re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", str(s or ""))


def _date_glyph_fix(s: str) -> str:
    """把被认成符号的月份数字掰回来。

    身份证背面的有效期是针式点阵打印，`08` 实测会被认成 `℃&`、`℃ 8` 之类：
    同一个字符在同一张图上两处出现误认方式一致，所以这条替换在日期串里很稳。
    """
    # 只挤掉紧邻 ℃ / & 的空格（`℃ &` 中间常夹一格，不然配不上）。
    # 数字之间的空格必须留：`2015.03.07 2035.03.07` 挤掉会粘成 `72035`，
    # 第二段日期从此读不出来。
    s = re.sub(r"\s+(?=[℃&])|(?<=[℃&])\s+", "", s)
    s = s.replace("℃&", ".08.")
    s = s.replace("℃", ".0")
    s = s.replace("&", "8.")
    return s


_STUB_DATE = re.compile(
    r"(20\d{2})\s*(?:" + _DATE_SEP + r"\s*){2,3}(\d{1,2})(?!\d)")


def _date_stubs(scan: str) -> list[tuple[int, int]]:
    """捞「只剩年份和日、月份整个没认出来」的残片：2017 ． ． 24"""
    return [(int(y), int(d)) for y, d in _STUB_DATE.findall(scan)]


def _fill_by_stub(base: str, stubs) -> list[str]:
    """用残片补出另一端的日期。

    身份证有效期的起止是「同月同日」，只有年份不同（2017.08.24-2037.08.24）。
    所以一端读全了就够：另一端的年 + 相同的月日 就是完整日期。
    日对不上就不补，宁缺勿错。
    """
    try:
        by, bm, bd = (int(x) for x in str(base).split("-"))
    except Exception:
        return []
    out = []
    for y, d in stubs:
        if d != bd or y == by:
            continue
        out.append(f"{y:04d}-{bm:02d}-{bd:02d}")
    return out


def _add_expiry(lines: list[str], out: dict) -> None:
    for ln in lines:
        if "长期" in ln:
            _add(out, "expiry", "长期", 2, False)
            continue
        m = _DATE_RANGE.search(ln)
        if m:
            _add(out, "expiry", re.sub(r"\s+", "", m.group(0)), 2, False)


def _add_holder_hanzi(lines: list[str], out: dict) -> None:
    for ln in lines:
        t = ln.strip()
        t2 = re.sub(r"^姓名\s*[:：]?\s*", "", t)
        if _HANZI.fullmatch(t2) and "驾驶证" not in t2 and "身份证" not in t2:
            _add(out, "holder", t2, 2, False)
            break


# ---------------------------------------------------------------- 各证件类型
# 身份证版式上的标签：剥值、排除误命中共用
_CN_ID_LABELS = ("姓名", "性别", "民族", "出生", "住址", "公民身份号码",
                 "签发机关", "有效期限", "中华人民共和国", "居民身份证")
# 判姓名时先抹掉这些字，抹完剩不到两个汉字就不是人名（「男民汉」这类）
_NOT_NAME = str.maketrans("", "", "男女汉民族性别")


def _strip_label(text: str, labels: tuple) -> str:
    """剥掉行首的字段标签（「姓名」「签发机关」等），连同冒号与空格。"""
    t = (text or "").strip()
    for lb in labels:
        if t.startswith(lb):
            t = t[len(lb):]
            break
    return t.strip(" :：\t")


def _iso(s: str) -> str:
    """2015.03.07 / 2015·03·07 / 2015，03，07 / 2015年3月7日 → 2015-03-07；认不出原样返回。"""
    t = (s or "").strip().replace("年", "-").replace("月", "-").replace("日", "")
    t = re.sub(r"[.\/·．，,、]", "-", t)
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if not m:
        # 年份只认出两位（2037 读成 37）：二代证、卡类日期都是 20xx，补足再判断
        m2 = re.match(r"(\d{2})-(\d{1,2})-(\d{1,2})$", t)
        if not m2:
            return s
        t = "20" + t
        m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
        if not m:
            return s
    return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


# 数字里最常见的形近字母误认：同一张证件图换个压缩率 OCR 就可能把 5 认成 S。
# 只在「本来就该是数字」的段落上做替换，不动机关名、姓名里的真实字母。
_NUM_FIX = str.maketrans({
    "O": "0", "o": "0", "Q": "0", "D": "0",
    "S": "5", "s": "5",
    "I": "1", "l": "1", "i": "1", "|": "1",
    "Z": "2", "z": "2",
    "B": "8", "b": "6", "G": "6",
})


# 常见单姓（百家姓 + 现代高频补充）。用途只有一个：
# OCR 常在姓名前多认一个字（「雷旭」→「芒雷旭」），而中文姓名首字必是姓氏，
# 所以「首字不像姓、次字像姓」时把首字去掉。
_SURNAMES = set(
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜戚谢邹喻"
    "柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳酆鲍史唐费廉岑薛雷贺倪汤"
    "滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平黄和穆萧尹姚邵湛汪祁毛禹狄"
    "米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝董梁杜阮蓝闵席季麻强贾路娄危江童颜郭"
    "梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍虞万支柯昝管卢莫经房裘缪干解应宗丁宣贲邓"
    "郁单杭洪包诸左石崔吉钮龚程嵇邢滑裴陆荣翁荀羊於惠甄曲家封芮羿储靳汲邴糜松"
    "井段富巫乌焦巴弓牧隗山谷车侯宓蓬全郗班仰秋仲伊宫宁仇栾暴甘钭厉戎祖武符刘"
    "景詹束龙叶幸司韶郜黎蓟薄印宿白怀蒲邰从鄂索咸籍赖卓蔺屠蒙池乔阴胥能苍双闻"
    "莘党翟谭贡劳逄姬申扶堵冉宰郦雍却璩桑桂濮牛寿通边扈燕冀郏浦尚农温别庄晏柴"
    "瞿阎充慕连茹习宦艾鱼容向古易慎戈廖庾终暨居衡步都耿满弘匡国文寇广禄阙东欧"
    "殳沃利蔚越夔隆师巩厍聂晁勾敖融冷訾辛阚那简饶空曾毋沙乜养鞠须丰巢关蒯相查"
    "后荆红游竺权逯盖益桓公"
    # 现代高频、百家姓里没单列的
    "覃冼招禤区麦银揭盘陀玉柒奉母淡闭南信释由化"
)


def _name_after_label(flat: str) -> str:
    """从「姓X…」一行里取出名字。

    OCR 把「姓名」两个字本身认错是常事（「名」→「各」），所以不要求严格是
    「姓名」：只要以「姓」开头，就剥掉「姓 + 1 字」，再截到下一个版式标签为止。
    """
    if len(flat) < 4 or flat[0] != "姓":
        return ""
    rest = flat[2:]
    cut = len(rest)
    for lb in _CN_ID_LABELS:
        i = rest.find(lb)
        if i > 0:
            cut = min(cut, i)
    rest = rest[:cut]
    if 2 <= len(rest) <= 4 and _HANZI.fullmatch(rest):
        return rest
    return ""


def _trim_stray_surname(name: str) -> str:
    """去掉 OCR 在姓名前多加的一个字：「芒雷旭」→「雷旭」。

    只在「首字不在常见姓氏、次字在常见姓氏」时动手；复姓、生僻姓、
    少数民族长名字都保持原样。
    """
    t = (name or "").strip()
    if len(t) < 3:
        return t
    if t[0] in _SURNAMES:
        return t
    if t[1] in _SURNAMES:
        return t[1:]
    return t


def _cn_id_birth(num: str) -> str:
    """18 位身份证号第 7–14 位即生日；号码校验不过就不认。"""
    v = str(num or "").upper()
    if len(v) != 18 or not v[:17].isdigit():
        return ""
    if _check("cn_id", v) is False:
        return ""
    y, m, d = v[6:10], v[10:12], v[12:14]
    if not (y.isdigit() and m.isdigit() and d.isdigit()):
        return ""
    yi, mi, di = int(y), int(m), int(d)
    if not (1900 <= yi <= 2100 and 1 <= mi <= 12 and 1 <= di <= 31):
        return ""
    return f"{y}-{m}-{d}"


_ID_W = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
_ID_CK = "10X98765432"
# 点阵打印里最容易互认的几个数字
_ID_NEAR = {"8": "960", "9": "84", "6": "8509", "0": "69", "5": "63",
            "3": "52", "1": "7", "7": "1", "2": "3"}


def _id_ok(num: str) -> bool:
    """18 位身份证校验位对不对（GB 11643），且省码、生日段得讲得通。

    只过校验位不够：`022010619860806133` 校验位也恰好对，但省级码 02 不存在、
    生日段也对不上，属于「一个山寨号恰好过关」，写进去比不填更糟。
    """
    if not re.fullmatch(r"\d{17}[\dX]", num):
        return False
    if not (11 <= int(num[:2]) <= 65):
        return False
    s = sum(int(c) * w for c, w in zip(num[:17], _ID_W))
    if _ID_CK[s % 11] != num[-1]:
        return False
    return bool(_cn_id_birth(num))


def _id_pick(digits: str) -> str:
    """从一长串数字里挑出真正合法的身份证号。

    拍照识别常把 8 认成 9、6 认成 0，或整体多／少一位。直接在串上滑动取
    18 位窗口、逐个过校验位，比「取头一个 18 位」准得多；都不通过时再对
    每位试换形近数字。号码对了，生日就跟着对。
    """
    digs = re.sub(r"[^0-9Xx]", "", digits or "").upper()
    if len(digs) < 18:
        return ""
    for i in range(len(digs) - 17):
        w = digs[i:i + 18]
        if _id_ok(w):
            return w
    return ""


def _id_repair(num: str, born: str) -> str:
    """校验位不过时，用正面读到的生日段替换中间 8 位，再重算校验位。

    点阵打印的 0806 会被认成 0305 这种整体错位，逐位换形近数字救不回来；
    但「出生 1986 年 8 月 6 日」那行字大、几乎不会错，拿它反推最可靠。
    """
    if len(num) != 18:
        return ""
    b = re.sub(r"[^0-9]", "", born or "")
    if len(b) != 8:
        return ""
    # 明显错位（首位 0、省级码不在 11–65）就别硬修，修出来的号只会更离谱
    if num[0] == "0" or not (11 <= int(num[:2]) <= 65):
        return ""
    # 年份得在原串里真出现过，否则说明整串都错位了，不是「只丢了月份」
    if b[:4] not in num:
        return ""
    head, tail = num[:6], num[14:17]
    if not (head.isdigit() and tail.isdigit()):
        return ""
    fixed = head + b + tail
    s = sum(int(c) * w for c, w in zip(fixed, _ID_W))
    cand = fixed + _ID_CK[s % 11]
    return cand if cand != num else ""


def _birth_from_lines(lines: list[str]) -> str:
    """正面生日：先看带「出生」标签的行，退一步只认「1990年3月7日」这种全汉字写法。

    退这一步是因为「出生」两个字常被拆行、只认出一个「出」，
    而背面有效期是 2017.08.24 这种点分隔，不会被这条规则误抓。
    """
    for ln in lines:
        raw = (ln or "").strip()
        if "出生" not in raw and "生日" not in raw:
            continue
        t = _strip_label(raw, ("出生日期", "出生", "生日"))
        mm = re.search(r"(?:19|20)\d{2}\s*[年.\-/]\s*\d{1,2}\s*[月.\-/]\s*\d{1,2}", t)
        if mm:
            return _iso(mm.group(0))
    for ln in lines:
        mm = re.search(r"(?:19|20)\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日?",
                       str(ln or ""))
        if mm:
            return _iso(mm.group(0))
    return ""


def _cn_id(lines: list[str], out: dict) -> None:
    """居民身份证：号码是权威，其余字段只做「剥掉标签」这一步。

    这段以前有三处是错的：
      1. 完全没取生日。正面「出生 1990 年 3 月 7 日」和号码第 7–14 位是同一件事，
         但 OCR 容易把 0/8、1/7 认混；号码自带校验位，以号码推算为准。
      2. 姓名取「号码行前后第一个 2~4 汉字行」，身份证常被识别成「姓名张三」——
         四个汉字正好命中，标签成了名字的一部分。改成先找「姓名」标签再剥掉。
      3. 「有效期限 2015.03.07-2035.03.07」整段塞进到期日。改成拆成签发日 + 到期日。
    """
    # 中文按字切块时标签会断成「签 发 机 关」，后面所有标签匹配都得先挤掉汉字间空格
    lines = [_squeeze_hanzi(x) for x in lines]
    num = ""
    # 号码里混进 O/S/I 这类形近字母时先掰回来（"…3O7…" → "…307…"）。
    # 只在「去掉非数字后够 17 位」的行上做，不动住址、机关名里的真实字母。
    cands: list[str] = []
    for ln in lines:
        digits = re.sub(r"[^0-9XxOoSsIlZzBbGQ]", "", _norm(ln or ""))
        if len(digits) >= 17:
            cands.append(digits.translate(_NUM_FIX))
    m = re.search(r"\d{17}[\dXx]", " ".join(cands))
    born_line = _birth_from_lines(lines)
    if m:
        picked = _id_pick(" ".join(cands)) or m.group(0).upper()
        guessed = False
        if not _id_ok(picked) and born_line:
            rep = _id_repair(picked, born_line)
            if rep:
                _LOG.info("OCR 身份证号按生日段重建：%s → %s", _mask(picked), _mask(rep))
                picked, guessed = rep, True
        ok = _id_ok(picked)
        score = 3 if ok else 1
        if picked != m.group(0).upper() and not guessed:
            _LOG.info("OCR 身份证号按校验位纠正：%s → %s", _mask(m.group(0)), _mask(picked))
        if not ok:
            # 校验位不过（或省码/生日段讲不通）就是错号，写进去只会连带算错生日 —— 宁可不填
            _LOG.info("OCR 身份证号校验不过，不填：%s", _mask(picked))
        else:
            _add(out, "number", picked, score, guess=guessed)
            num = picked

    born = _cn_id_birth(num) if (num and _id_ok(num)) else ""
    if born:
        _add(out, "birth", born, 3, False)
    elif born_line:
        # 号码没认全时退回正面「出生」那行，标记为猜的。
        # 只认带「出生 / 生日」字样的行 —— 否则背面的「有效期限 2015.03.07」
        # 会被当成生日，签发日变出生日。
        _add(out, "birth", born_line, 1, True)

    # 姓名：先认「姓名」标签行，认不到再看独立的纯汉字行（排除版式标签）
    holder = ""
    # 第一优先：「姓X…」——标签两个字也可能被认错（「姓名」→「姓各」），
    # 所以不要求严格是「姓名」，剥掉「姓+1 字」再截到下一个版式标签
    for ln in lines:
        cand = _name_after_label(re.sub(r"\s+", "", ln or ""))
        if cand:
            holder = cand
            break
    if not holder:
        for ln in lines:
            raw = (ln or "").strip()
            t = _strip_label(raw, ("姓名",))
            if t and t != raw and _HANZI.fullmatch(t):
                holder = t
                break
    if not holder:
        for ln in lines:
            t = re.sub(r"\s+", "", ln or "")
            if not _HANZI.fullmatch(t) or len(t) > 6:
                continue
            if any(t.startswith(x) for x in _CN_ID_LABELS):
                continue
            # 「性别 男 民族 汉」剥完标签只剩「男民汉」，那不是名字。
            # 这类行去掉男/女/汉/民族/性别之后剩不下两个字，一律不认。
            rest = t.translate(_NOT_NAME)
            if len(rest) < 2:
                continue
            holder = t
            break
    if holder:
        _add(out, "holder", _trim_stray_surname(holder), 2, False)

    # 签发机关：优先带「签发机关」标签的行，其次含「公安局」的行
    for ln in lines:
        if "签发机关" in ln:
            t = _strip_label(ln, ("签发机关",))
            if t and "公安" in t:
                _add(out, "issuer", t, 2, False)
                break
    for ln in lines:
        if "公安局" in ln:
            _add(out, "issuer", _strip_label(ln, ("签发机关",)), 1, False)
            break

    # 有效期限：起止两端分开取；「长期」照原样写。
    # 中文 OCR 会把 2015.03.07 认成 2015·03·07，把中间的横杠认成「一」，
    # 还可能把 2035 认成 203S —— 所以先掰正形近字母，再把两段日期分别捞出来。
    joined = " ".join(lines)
    # 只扫不含「出生」的行：正面「出生 1990 年 3 月 7 日」也是合法日期格式，
    # 混进来会被当成签发日。出生那一项有专门的 _birth_from_lines。
    scan_src = " ".join(ln for ln in lines
                        if "出生" not in (ln or "") and "生日" not in (ln or ""))
    scan = _date_glyph_fix(scan_src.translate(_NUM_FIX))
    # 年份四位优先（19xx/20xx），退一步允许只认出两位（2037 → 37）；
    # `(?<!\d)` 是关键：否则 1990 会被从中间切开成 90，补成 2090。
    dates = [_iso(x) for x in re.findall(
        r"(?<!\d)(?:(?:19|20)\d{2}|\d{2})\s*" + _DATE_SEP +
        r"\s*\d{1,2}\s*" + _DATE_SEP + r"\s*\d{1,2}", scan)]
    if "长期" in joined and dates:
        _add(out, "issueDate", dates[0], 2, False)
        _add(out, "expiry", "长期", 2, False)
    elif len(dates) >= 2:
        _add(out, "issueDate", dates[0], 2, False)
        _add(out, "expiry", dates[1], 2, False)
    elif len(dates) == 1:
        extra = _fill_by_stub(dates[0], _date_stubs(scan))
        if extra:
            two = sorted([dates[0]] + extra)
            _LOG.info("OCR 有效期另一端按同月同日补出：%s", two)
            _add(out, "issueDate", two[0], 2, False)
            _add(out, "expiry", two[-1], 2, False)
        else:
            _add(out, "expiry", dates[0], 2, False)
    else:
        _add_expiry(lines, out)


def _cn_passport(lines: list[str], out: dict) -> None:
    mrz = _find_mrz(lines)
    if mrz:
        _parse_mrz(*mrz, out)
        return
    m = re.search(r"[EGDSP]\d{8}", " ".join(lines))
    if m:
        val = m.group(0)
        ok = _check("cn_passport", val)
        score = 3 if ok is True else 2 if ok is None else 1
        _add(out, "number", val, score, guess=(ok is False))


def _cn_driver(lines: list[str], out: dict) -> None:
    joined = " ".join(lines)
    num = None
    m = re.search(r"证号\s*[:：]?\s*(\d{17}[\dXx])", joined)
    if m:
        num = m.group(1).upper()
    else:
        m = re.search(r"(\d{12})", " ".join(_norm(x) for x in lines))
        if m:
            num = m.group(1)
    if num:
        ok = _check("cn_driver_no", num)
        score = 3 if ok is True else 2 if ok is None else 1
        _add(out, "number", num, score, guess=(ok is False))
    _add_holder_hanzi(lines, out)
    cat = None
    for ln in lines:
        # 「准驾车型」标签优先。中文 OCR 会剥掉行内空格，标签和值粘成
        # 「准驾车型C1」，此时 \b 在汉字与字母之间不成立（两边都是 \w），
        # 靠词边界永远匹配不到，必须用后向断言排除字母数字。
        m = re.search(r"准驾车型\s*[:：]?\s*(AM|A1|A2|A3|B1|B2|C1|C2)(?![A-Za-z0-9])", ln)
        if m:
            cat = m.group(1)
            break
    if cat is None:
        for ln in lines:
            # 没有标签时退化匹配，只收两位车型码（单字母 A/B/C 误伤太大）
            m = re.search(r"(?<![A-Za-z0-9])(AM|A1|A2|A3|B1|B2|C1|C2)(?![A-Za-z0-9])", ln)
            if m:
                cat = m.group(1)
                break
    if cat:
        _add(out, "category", cat, 2, False)
    _add_expiry(lines, out)


_PROV = "京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤川琼藏宁青"


def _cn_vehicle(lines: list[str], out: dict) -> None:
    joined = " ".join(lines)
    m = re.search(rf"[{_PROV}][A-Z][A-Z0-9]{{5,6}}", joined)
    if m:
        plate = m.group(0)
        ok = _check("cn_vehicle_no", plate)
        score = 3 if ok is True else 2 if ok is None else 1
        _add(out, "plate", plate, score, guess=(ok is False))
    m = re.search(r"([A-HJ-NPR-Z0-9]{17})", " ".join(_norm(x) for x in lines))
    if m:
        _add(out, "vin", m.group(0), 2, False)
    m = _DATE_SINGLE.search(joined)
    if m:
        _add(out, "issueDate", re.sub(r"\s+", "", m.group(0)), 2, False)


def _tw_id(lines: list[str], out: dict) -> None:
    joined = " ".join(lines)
    m = re.search(r"([A-Z]\d{9})", joined)
    if m:
        val = m.group(1)
        ok = _check("tw_id", val)
        score = 3 if ok is True else 2 if ok is None else 1
        _add(out, "number", val, score, guess=(ok is False))
    _add_holder_hanzi(lines, out)
    m = re.search(r"(\d{3})/(\d{2})/(\d{2})", joined)
    if m:
        roc, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
        year = roc + 1911
        _add(out, "birth", f"{year:04d}-{mm:02d}-{dd:02d}", 2, False)


def _tw_nhi(lines: list[str], out: dict) -> None:
    m = re.search(r"(\d{12})", " ".join(_norm(x) for x in lines))
    if m:
        _add(out, "number", m.group(1), 2, False)
    _add_holder_hanzi(lines, out)


def _hk_id(lines: list[str], out: dict) -> None:
    joined = " ".join(lines)
    m = re.search(r"[A-Z]{1,2}\d{6}(?:\([\dA]\))?", joined)
    if m:
        val = m.group(0)
        ok = _check("hk_id", re.sub(r"[()（）]", "", val))
        score = 3 if ok is True else 2 if ok is None else 1
        _add(out, "number", val, score, guess=(ok is False))


def _mo_id(lines: list[str], out: dict) -> None:
    joined = " ".join(lines)
    m = re.search(r"([157]\d{6}\(\d\))", joined)
    if m:
        _add(out, "number", m.group(1), 2, False)


_US_STATES = {
    "CA", "NY", "TX", "FL", "WA", "IL", "PA", "OH", "GA", "NC", "MI", "NJ",
    "VA", "AZ", "MA", "TN", "IN", "MO", "MD", "WI", "CO", "MN", "SC", "AL",
    "KY", "LA", "OK", "CT", "UT", "NV", "AR", "KS", "NM", "NE", "ID", "HI",
    "NH", "ME", "MT", "RI", "DE", "SD", "ND", "AK", "DC", "VT", "WY",
}


def _us_id(lines: list[str], out: dict) -> None:
    joined = " ".join(lines)
    num = None
    m = re.search(r"(?:DL|ID)\s*[:：]?\s*([A-Z0-9]{5,})", joined, re.I)
    if m:
        num = m.group(1).upper()
    else:
        best = ""
        for tok in re.findall(r"[A-Z0-9]{5,}", joined.upper()):
            if len(tok) > len(best):
                best = tok
        num = best or None
    if num:
        # 启发式：靠近 DL/ID 或最长字母数字串，guess=True
        _add(out, "number", num, 1, True)
    for st in _US_STATES:
        if re.search(rf"\b{st}\b", joined.upper()):
            _add(out, "nationality", st, 1, True)
            break


def _us_ssn(lines: list[str], out: dict) -> None:
    joined = " ".join(lines)
    m = re.search(r"(\d{3}-\d{2}-\d{4})", joined)
    if m:
        val = m.group(1)
        ok = _check("us_ssn", val)
        score = 3 if ok is True else 2 if ok is None else 1
        _add(out, "number", val, score, guess=(ok is False))


def _us_medicare(lines: list[str], out: dict) -> None:
    m = re.search(r"([A-Z0-9]{11})", " ".join(_norm(x) for x in lines))
    if m:
        val = m.group(1)
        ok = _check("us_medicare", val)
        score = 3 if ok is True else 2 if ok is None else 1
        _add(out, "number", val, score, guess=(ok is False))


def _eu_id(lines: list[str], out: dict) -> None:
    joined = " ".join(lines)
    m = re.search(r"(?:ID|身份证)\s*[:：]?\s*([A-Z0-9]{6,20})", joined, re.I)
    val = m.group(1) if m else None
    if not val:
        toks = re.findall(r"[A-Z0-9]{6,20}", joined.upper())
        val = max(toks, key=len) if toks else None
    if val:
        # 宽松启发式：附近串 / 最长串，guess=True
        _add(out, "number", val, 1, True)


_CATS = ["AM", "A1", "A2", "A3", "B1", "B2", "C1", "C2", "D1", "DE",
         "BE", "CE", "A", "B", "C", "D"]


def _eu_dl(lines: list[str], out: dict) -> None:
    joined = " ".join(lines)
    found = []
    for c in _CATS:
        if re.search(rf"\b{c}\b", joined, re.I) and c not in found:
            found.append(c)
    if found:
        _add(out, "category", " ".join(found), 2, False)


def _eu_residence(lines: list[str], out: dict) -> None:
    joined = " ".join(lines)
    m = re.search(r"permit\s*no\.?\s*[:：]?\s*([A-Z0-9]{4,})", joined, re.I)
    if m:
        _add(out, "number", m.group(1).upper(), 1, True)
    m = _DATE_SINGLE.search(joined)
    if m:
        _add(out, "expiry", re.sub(r"\s+", "", m.group(0)), 2, False)


def _iban(lines: list[str], out: dict) -> None:
    joined = " ".join(lines).upper()
    m = re.search(r"([A-Z]{2}\d{2}[A-Z0-9]{11,30})", joined)
    if not m:
        return
    val = m.group(1)
    ok = None
    try:
        fn = getattr(_docids, "iban", None)
        if callable(fn):
            ok, _reason = fn(val)
    except Exception:
        ok = None
    if ok is None:
        ok = _check("iban", val)
    score = 3 if ok is True else 2 if ok is None else 1
    _add(out, "number", val, score, guess=(ok is False))


def _uk_passport(lines: list[str], out: dict) -> None:
    m = re.search(r"(\d{9})", " ".join(_norm(x) for x in lines))
    if m:
        val = m.group(1)
        ok = _check("uk_passport", val)
        score = 3 if ok is True else 2 if ok is None else 1
        _add(out, "number", val, score, guess=(ok is False))


def _card(lines: list[str], out: dict) -> None:
    norm_all = " ".join(_norm(x) for x in lines)
    m = re.search(r"(\d{16,19})", norm_all)
    if m:
        _add(out, "number", m.group(1), 2, False)
    m = re.search(r"\b(\d{2}/\d{2})\b", " ".join(lines))
    if m:
        _add(out, "expiry", m.group(1), 2, False)
    for ln in lines:
        t = ln.strip()
        if re.fullmatch(r"[A-Z][A-Z\s]{2,}", t) and " " in t:
            # 全大写拉丁字母行 = 启发式猜的持卡人
            _add(out, "holder", t, 1, True)
            break


def _generic(lines: list[str], out: dict) -> None:
    best = ""
    for ln in lines:
        for tok in re.findall(r"\d+", ln):
            if len(tok) > len(best):
                best = tok
    if best:
        _add(out, "number", best, 1, True)


_EXTRACTORS = {
    "cn_id": _cn_id,
    "cn_passport": _cn_passport,
    "cn_driver": _cn_driver,
    "cn_vehicle": _cn_vehicle,
    "cn_social": _cn_id,
    "tw_id": _tw_id,
    "tw_nhi": _tw_nhi,
    "tw_driver": _cn_driver,
    "tw_passport": _cn_passport,
    "hk_id": _hk_id,
    "mo_id": _mo_id,
    "hk_mainland_pass": _cn_passport,
    "us_passport": _cn_passport,
    "us_dl": _us_id,
    "us_state_id": _us_id,
    "us_ssn": _us_ssn,
    "us_medicare": _us_medicare,
    "eu_id": _eu_id,
    "eu_dl": _eu_dl,
    "eu_residence": _eu_residence,
    "iban": _iban,
    "uk_passport": _uk_passport,
    "card": _card,
}


# ---------------------------------------------------------------- 对外契约
# 中文 OCR 是按字吐的，这几类证件统一先剥空格；英文证件保持原样（空格有意义）
_CN_TYPES = ("cn_id", "cn_passport", "cn_driver", "cn_vehicle",
             "tw_id", "tw_nhi", "hk_id", "mo_id")


def _despace(lines: list[str]) -> list[str]:
    """中文证件：去掉行内所有空格。

    winrt 的中文引擎不按词、按字输出 —— 「姓 名 张 三」
    「公 民 身 份 号 码 110101…」，连日期都拆成「201 5 · 03 · 07」。
    不剥空格，按「姓名」「公安局」这类连续词做的匹配一条都命中不了，
    之前只有身份证号能认出来，正是因为号码那边本来就先去空格。
    """
    return [re.sub(r"\s+", "", ln or "") for ln in lines]


def extract(type_id: str, lines: list[str]) -> dict:
    """按证件类型抽字段；返回 {字段key: {"value": str, "guess": bool}}。绝不抛异常。"""
    out: dict = {}
    try:
        if not lines:
            return {}
        clean = [x for x in lines if isinstance(x, str)]
        if not clean:
            return {}
        tid = str(type_id or "")
        if tid in _CN_TYPES or tid.startswith(("cn_", "tw_", "hk_", "mo_")):
            clean = _despace(clean)
        fn = _EXTRACTORS.get(tid) or _generic
        fn(clean, out)
    except Exception:
        return {}
    res: dict = {}
    for k, v in out.items():
        res[k] = {"value": v.get("value", ""), "guess": bool(v.get("guess", False))}
    return res


_AVAIL = None
_engine = None


def _winrt_import(mod_name: str):
    try:
        return __import__("winrt." + mod_name, fromlist=["*"])
    except ImportError:
        return __import__("winsdk." + mod_name, fromlist=["*"])


def _first_lang_tag(ocr_mod) -> str:
    """取本机已装的第一个 OCR 语言（没装中文包时也能用英文包兜着）。"""
    try:
        for lang in ocr_mod.OcrEngine.available_recognizer_languages:
            tag = str(getattr(lang, "language_tag", "") or "")
            if tag:
                return tag
    except Exception:
        pass
    return "zh-Hans-CN"


def _make_engine(ocr_mod, tag: str):
    """按语言标签造引擎；新版 winrt 绑定没有 try_create_from_user_language，
    老版 winsdk 才有，所以这里按"语言 → 用户语言 → 已装第一个"三级回退。"""
    try:
        globalization = _winrt_import("windows.globalization")
        eng = ocr_mod.OcrEngine.try_create_from_language(globalization.Language(tag))
        if eng is not None:
            return eng
    except Exception:
        pass
    for name in ("try_create_from_user_language",):
        fn = getattr(ocr_mod.OcrEngine, name, None)
        if fn is not None:
            try:
                eng = fn()
                if eng is not None:
                    return eng
            except Exception:
                pass
    try:
        return ocr_mod.OcrEngine.try_create_from_language(
            _winrt_import("windows.globalization").Language(_first_lang_tag(ocr_mod)))
    except Exception:
        return None


def languages() -> list[str]:
    """本机装了哪些 OCR 语言包（language_tag 字符串）。装不上就返回空列表。"""
    try:
        ocr_mod = _winrt_import("windows.media.ocr")
        return [str(x.language_tag) for x in ocr_mod.OcrEngine.available_recognizer_languages]
    except Exception:
        return []


def available() -> tuple[bool, str]:
    """本机能不能跑 OCR；结果缓存，绝不抛异常。

    返回 (能不能用, 不能用的中文原因)；能用时原因是空串。
    """
    global _AVAIL, _engine
    if _AVAIL is not None:
        return _AVAIL
    try:
        ocr_mod = _winrt_import("windows.media.ocr")
        tag = _first_lang_tag(ocr_mod)
        engine = _make_engine(ocr_mod, tag)
        if engine is None:
            _AVAIL = (False, "本机没装 OCR 语言包，可手动填")
            return _AVAIL
        _engine = engine
        _AVAIL = (True, "")
    except Exception:
        _AVAIL = (False, "本机不支持自动识别，可手动填")
    return _AVAIL


def recognize(image_bytes: bytes, lang: str = "") -> tuple[list[str], str]:
    """识别图片，返回 (文本行列表, 错误原因)；任何失败返回 ([], 中文原因)。

    lang: "zh-Hans-CN" / "en-US"；空串按界面语言自动选。
    流程：字节写临时文件 → StorageFile → BitmapDecoder → SoftwareBitmap → OcrEngine；
    识别完立刻删临时文件。
    """
    try:
        ok, _reason = available()
        if not ok:
            return ([], "本机不支持自动识别，可手动填")
        if not image_bytes:
            return ([], "图片数据为空")
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        try:
            tmp.write(image_bytes)
            tmp.close()
            lines, err = _recognize_file(tmp.name, lang)
            if not lines:
                _dump_fail(image_bytes)      # 留一张原图，便于事后查为什么没读出来
            return (lines, err)
        finally:
            try:
                os.remove(tmp.name)
            except OSError:
                pass
    except Exception:
        return ([], "识别失败")


_NO_TEXT = "四个方向都没读出文字，换张更清楚的"


def _dump_fail(image_bytes: bytes) -> None:
    """识别彻底失败时把原图落到 logs/ocr_fail/，只留最近 10 张。

    这只是本地排错用，不联网；写不进去（只读目录、权限问题）就静默放弃。
    """
    try:
        import time

        base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        d = os.path.join(base, "PwmVault", "logs", "ocr_fail")
        os.makedirs(d, exist_ok=True)
        name = time.strftime("%Y%m%d-%H%M%S") + "-%d.jpg" % (len(image_bytes) % 1000)
        with open(os.path.join(d, name), "wb") as f:
            f.write(image_bytes)
        files = sorted(
            (os.path.join(d, x) for x in os.listdir(d)),
            key=lambda p: os.path.getmtime(p), reverse=True)
        for old in files[10:]:
            try:
                os.remove(old)
            except OSError:
                pass
    except Exception:
        pass


def _dump_last(path: str) -> None:
    """成功识别也留一张原图，只留最近 3 张。

    身份证背面那行「有效期限」的字太小，只有在真实照片上才好调参；
    用户点一次「重新识别」，这里就有一份可以离线复现的样本。
    位置在 %LOCALAPPDATA%\\PwmVault\\logs\\ocr_last\\，不要可以整目录删掉。
    """
    try:
        import shutil

        base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        d = os.path.join(base, "PwmVault", "logs", "ocr_last")
        os.makedirs(d, exist_ok=True)
        import time

        ext = os.path.splitext(path)[1] or ".jpg"
        name = time.strftime("%Y%m%d-%H%M%S") + ext
        shutil.copyfile(path, os.path.join(d, name))
        files = sorted(
            (os.path.join(d, x) for x in os.listdir(d)),
            key=lambda p: os.path.getmtime(p), reverse=True)
        for old in files[3:]:
            try:
                os.remove(old)
            except OSError:
                pass
    except Exception:
        pass


def _crop_zoom(path: str, orient_name: str, box, size, smooth: bool = True) -> bytes | None:
    """按识别时的几何（EXIF 正立 → 旋转 → 缩放）还原坐标，裁出这一行放大。"""
    try:
        from PySide6.QtCore import QBuffer, QIODevice, Qt
        from PySide6.QtGui import QImageReader, QTransform
    except Exception:
        return None
    try:
        rd = QImageReader(path)
        rd.setAutoTransform(True)
        img = rd.read()
        if img.isNull():
            return None
        ang = {"CLOCKWISE90_DEGREES": 90, "CLOCKWISE180_DEGREES": 180,
               "CLOCKWISE270_DEGREES": 270}.get(orient_name, 0)
        if ang:
            img = img.transformed(QTransform().rotate(ang))
        if size and size[0] > 0 and size[1] > 0 and \
                (img.width(), img.height()) != (size[0], size[1]):
            img = img.scaled(size[0], size[1],
                             Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        x, y, w, h = box
        if w < 16 or h < 6:
            return None
        pad_x = max(10, w // 30)
        pad_y = max(8, h // 2)
        rx = max(0, x - pad_x)
        ry = max(0, y - pad_y)
        rw = min(img.width() - rx, w + pad_x * 2)
        rh = min(img.height() - ry, h + pad_y * 2)
        if rw < 8 or rh < 6:
            return None
        crop = img.copy(rx, ry, rw, rh)
        mode = (Qt.TransformationMode.SmoothTransformation if smooth
                else Qt.TransformationMode.FastTransformation)
        crop = crop.scaled(max(8, int(rw * _RETRY_ZOOM)),
                           max(8, int(rh * _RETRY_ZOOM)),
                           Qt.AspectRatioMode.IgnoreAspectRatio, mode)
        ba = QBuffer()
        ba.open(QIODevice.OpenModeFlag.WriteOnly)
        crop.save(ba, "PNG")
        data = bytes(ba.data())
        ba.close()
        return data or None
    except Exception:
        return None


def _retry_key_lines(path: str, orient_name: str, info: dict, lang: str) -> list[str]:
    """带「期限 / 签发机关 / 出生」的行如果只吐出半行数字，裁出来放大再认一遍。

    实测身份证背面原图整张识别只会得到
    「2017 ． ． 24 一 37 ， ` 24」——月份直接没了，两段日期都拼不出来。
    放大 4 倍后这一行的字高从二十来像素变成八十多，才读得全。
    """
    lines = list(info.get("lines") or [])
    boxes = info.get("boxes") or []
    size = info.get("size") or (0, 0)
    for i, ln in enumerate(lines):
        flat = re.sub(r"\s+", "", ln or "")
        if not flat or not any(k in flat for k in _RETRY_KEYS):
            continue
        # 判断标准是「这行能不能拼出完整日期」，不是「数字够不够多」：
        # 真机上「有效期限 2017 ℃ & 24 一 2037 ℃ & 24」有 12 位数字，
        # 按位数会被判成"已读全"直接跳过，月份其实一直是缺的。
        fixed = flat.translate(_NUM_FIX)
        if _DATE_RANGE.search(fixed) or _DATE_SINGLE.search(fixed):
            continue
        have = len(re.findall(r"\d", flat))
        box = boxes[i] if i < len(boxes) else None
        if not box or box[2] < 16:
            continue
        # 字高已经够（≥26px）就别动：实测把本来读得出 2017 的行放大后，
        # 反而读成「201 应」。只有针式小字（20px 上下）放大才有收益。
        if box[3] >= _RETRY_MIN_H:
            continue
        # 平滑放大和锐利放大各试一次：细笔画证件上两种结果差别很大，
        # 哪个能拼出完整日期就用哪个。
        best_merged = ""
        best_digits = have
        for smooth in (True, False):
            png = _crop_zoom(path, orient_name, box, size, smooth=smooth)
            if not png:
                continue
            got, _err = recognize(png, lang)
            if not got:
                continue
            merged = "".join(re.sub(r"\s+", "", g) for g in got)
            digits = len(re.findall(r"\d", merged))
            solid = bool(_DATE_SINGLE.search(merged.translate(_NUM_FIX)))
            _LOG.info("OCR 行内放大（%s）：第 %d 行 原 %d 位 → %d 位%s：%s",
                      "平滑" if smooth else "锐利", i + 1, have, digits,
                      "" if solid else "（未成完整日期）", _mask(merged))
            if solid and digits > best_digits:
                best_merged, best_digits = merged, digits
        # 只有「能拼出完整日期」才替换：放大后偶尔会把 2015 读成 20103，
        # 数字是变多了，但那串根本解析不出日期，换上去反而更糟。
        if best_merged:
            lines[i] = best_merged
    return lines


def _recognize_file(path: str, lang: str) -> tuple[list[str], str]:
    import asyncio

    global _IN_RETRY, _LAST_INFO
    engine = _engine
    if lang:
        try:
            ocr_mod = _winrt_import("windows.media.ocr")
            globalization = _winrt_import("windows.globalization")
            eng = ocr_mod.OcrEngine.try_create_from_language(globalization.Language(lang))
            if eng is not None:
                engine = eng
        except Exception:
            engine = _engine

    async def _run_once(orient_name: str):
        storage = _winrt_import("windows.storage")
        imaging = _winrt_import("windows.graphics.imaging")
        file = await storage.StorageFile.get_file_from_path_async(path)
        stream = await file.open_read_async()
        decoder = await imaging.BitmapDecoder.create_async(stream)
        # 新版 winrt 绑定叫 get_software_bitmap_async，老 winsdk 叫 get_softwarebitmap_async
        maker = getattr(decoder, "get_software_bitmap_async", None) or \
            getattr(decoder, "get_softwarebitmap_async")
        rot = _rot_enum(imaging, orient_name)
        # 小图先放大再识别：证件背面的日期字号本来就小，像素不够时整行都读不出来
        scale = None
        try:
            pw = int(getattr(decoder, "pixel_width", 0) or 0)
            ph = int(getattr(decoder, "pixel_height", 0) or 0)
            long_edge = max(pw, ph)
            if long_edge and long_edge < _ZOOM_LONG_EDGE:
                k = min(_ZOOM_MAX, _ZOOM_LONG_EDGE / float(long_edge))
                scale = (int(pw * k), int(ph * k))
        except Exception:
            scale = None

        async def _make(with_scale: bool):
            tr = None
            if rot is not None:
                # 手机拍的证件图常常横着/倒着存；OcrEngine 自己不认方向，
                # 必须在这里转正，否则整张图只吐出几个碎字。
                tr = imaging.BitmapTransform()
                tr.rotation = rot
                if with_scale and scale:
                    tr.scaled_width, tr.scaled_height = scale
            if tr is None:
                return await maker()
            return await maker(
                imaging.BitmapPixelFormat.BGRA8,
                imaging.BitmapAlphaMode.PREMULTIPLIED,
                tr,
                imaging.ExifOrientationMode.RESPECT_EXIF_ORIENTATION,
                imaging.ColorManagementMode.DO_NOT_COLOR_MANAGE,
            )

        bitmap = None
        for with_scale in ((True, False) if scale else (False,)):
            try:
                bitmap = await _make(with_scale)
                break
            except Exception:
                bitmap = None
        if bitmap is None:
            bitmap = await maker()
        result = await engine.recognize_async(bitmap)
        texts = [getattr(line, "text", "") for line in result.lines]
        boxes = []
        for line in result.lines:
            # 新版 winrt 绑定里 OcrLine 没有 bounding_rect（只有 words 有），
            # 老写法直接读会永远拿到 (0,0,0,0)，行内放大会静默失效。
            box = (0, 0, 0, 0)
            try:
                xs, ys, xe, ye = [], [], [], []
                for w in (getattr(line, "words", None) or []):
                    r = getattr(w, "bounding_rect", None)
                    if r is None:
                        continue
                    x0, y0 = float(r.x), float(r.y)
                    xs.append(x0)
                    ys.append(y0)
                    xe.append(x0 + float(r.width))
                    ye.append(y0 + float(r.height))
                if xs:
                    box = (int(min(xs)), int(min(ys)),
                           int(max(xe) - min(xs)), int(max(ye) - min(ys)))
            except Exception:
                box = (0, 0, 0, 0)
            if box == (0, 0, 0, 0):
                r = getattr(line, "bounding_rect", None)
                try:
                    box = (int(r.x), int(r.y), int(r.width), int(r.height))
                except Exception:
                    box = (0, 0, 0, 0)
            boxes.append(box)
        try:
            size = (int(bitmap.pixel_width), int(bitmap.pixel_height))
        except Exception:
            size = (0, 0)
        return {"lines": texts, "boxes": boxes, "size": size}

    def _call(orient_name: str) -> dict:
        try:
            return asyncio.run(_run_once(orient_name))
        except RuntimeError:
            # 已经在一个跑着的事件循环里（比如从 Qt 槽里调）：单开一个线程跑
            import threading

            box: dict = {}

            def _worker():
                try:
                    box["v"] = asyncio.run(_run_once(orient_name))
                except Exception as exc:      # noqa: BLE001
                    box["e"] = exc

            th = threading.Thread(target=_worker, daemon=True)
            th.start()
            th.join(20)
            if "e" in box:
                raise box["e"]
            return box.get("v") or {"lines": [], "boxes": [], "size": (0, 0)}

    try:
        best: dict = {"lines": [], "boxes": [], "size": (0, 0)}
        best_name = ""
        best_score = -1.0
        for name in _ORIENT_NAMES:
            try:
                info = _call(name)
            except Exception as exc:      # noqa: BLE001
                _LOG.warning("OCR 方向=%s 失败：%r", name, exc)
                continue
            lines = info["lines"]
            sc = _ocr_score(lines)
            _LOG.info("OCR 方向=%s 行数=%d 得分=%.1f", name, len(lines), sc)
            if sc > best_score:
                best, best_name, best_score = info, name, sc
                if not _IN_RETRY:         # 嵌套的放大重识别别把外层明细覆盖掉
                    _LAST_INFO = {"path": path, "orient": name, **info}
            if sc >= _SCORE_GOOD:
                break                     # 这个方向明显读对了，不用再试
        if not best["lines"]:
            return ([], _NO_TEXT)
        if _IN_RETRY:                     # 行内放大后的再识别：不再往里套
            best_lines = list(best["lines"])
        else:
            _IN_RETRY = True
            try:
                best_lines = _retry_key_lines(path, best_name, best, lang)
            finally:
                _IN_RETRY = False
        # 留一份原文在日志里，出问题能直接对着看是哪行没认对（号码打码）
        _LOG.info("OCR 采用 %d 行：%s", len(best_lines),
                  " | ".join(_mask(x) for x in best_lines))
        if not _IN_RETRY and not _NO_DUMP:   # 只留用户真正那张图
            _dump_last(path)
        return (best_lines, "")
    except Exception:
        return ([], "识别失败")


def _enhance_gray(path: str) -> bytes | None:
    """灰度 + 分位拉伸，返回 PNG 字节。

    实测用户那张正面身份证原图整张只吐出「圄」「叻」两个碎字，灰度拉一次
    对比度之后号码整行 220106198608061233 一个不差地读出来了。
    纯 Qt 实现（用 bytes.translate 做查表映射），不引入 numpy/Pillow。
    """
    try:
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QImage, QImageReader
    except Exception:
        return None
    try:
        rd = QImageReader(path)
        rd.setAutoTransform(True)
        img = rd.read()
        if img.isNull():
            return None
        gray = img.convertToFormat(QImage.Format.Format_Grayscale8)
        w, h = gray.width(), gray.height()
        if w < 64 or h < 64:
            return None
        stride = gray.bytesPerLine()
        raw = bytes(gray.constBits())[:stride * h]
        # 抽样算 2%/98% 分位（纵向每 1/120 一行、横向每 1/120 一个点）
        ys = max(1, h // 120)
        xs = max(1, w // 120)
        vals = []
        for y in range(0, h, ys):
            row = raw[y * stride: y * stride + w]
            vals.extend(row[::xs])
        if len(vals) < 32:
            return None
        vals.sort()
        lo = vals[int(len(vals) * 0.02)]
        hi = vals[int(len(vals) * 0.98)]
        if hi - lo < 24:
            return None                  # 对比度本来就够，别乱拉
        k = 255.0 / (hi - lo)
        lut = bytes(min(255, max(0, int((v - lo) * k))) for v in range(256))
        out = raw.translate(lut)
        res = QImage(out, w, h, stride, QImage.Format.Format_Grayscale8).copy()
        ba = QBuffer()
        ba.open(QIODevice.OpenModeFlag.WriteOnly)
        if not res.save(ba, "PNG"):
            return None
        data = bytes(ba.data())
        ba.close()
        return data or None
    except Exception:
        return None


def recognize_multi(image_bytes: bytes, lang: str = "") -> list[list[str]]:
    """同一张图给几组候选识别结果，按可信度降序。

    原图和「灰度拉伸图」各跑一遍：有的图上原图能读全、增强图反而糊；
    有的图正相反（用户那张正面就是原图全废、增强图读全号码和姓名）。
    调用方按顺序做字段合并、只补空的，就能两边的好处都拿到。
    """
    global _NO_DUMP
    try:
        ok, _r = available()
        if not ok or not image_bytes:
            return []
        import tempfile

        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.write(image_bytes)
        tmp.close()
        cands: list[tuple[float, list[str]]] = []
        tmp2 = ""
        try:
            lines, _err = _recognize_file(tmp.name, lang)
            if lines:
                cands.append((_ocr_score(lines), lines))
            eb = _enhance_gray(tmp.name)
            if eb:
                tmp2f = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
                tmp2f.write(eb)
                tmp2f.close()
                tmp2 = tmp2f.name
                _NO_DUMP = True
                try:
                    lines2, _e2 = _recognize_file(tmp2, lang)
                finally:
                    _NO_DUMP = False
                if lines2:
                    # 同分时原图优先：增强会抹掉一部分底纹细节
                    cands.append((_ocr_score(lines2) - 0.5, lines2))
                    _LOG.info("OCR 增强图 %d 行：%s", len(lines2),
                              " | ".join(_mask(x) for x in lines2))
        finally:
            for f in (tmp.name, tmp2):
                try:
                    if f:
                        os.remove(f)
                except OSError:
                    pass
        cands.sort(key=lambda t: -t[0])
        return [l for _s, l in cands]
    except Exception:
        return []


def extract_multi(type_id: str, line_sets: list[list[str]]) -> dict:
    """多组候选行集合并抽字段：前一组优先，只补空、只把「猜的」升级成「确定的」。"""
    out: dict = {}
    for lines in line_sets or []:
        for k, v in (extract(type_id, lines) or {}).items():
            cur = out.get(k)
            if cur is None or not str(cur.get("value") or "").strip():
                out[k] = v
            elif cur.get("guess") and not v.get("guess"):
                out[k] = v
    return out


def _mask(s: str) -> str:
    """日志用：长数字串（证件号、卡号）只留头尾各 4 位。"""
    return re.sub(r"\d{15,}",
                  lambda m: m.group(0)[:4] + "*" * (len(m.group(0)) - 8) + m.group(0)[-4:],
                  str(s or ""))


_MIN_LONG_EDGE = 1400        # 短边图放大到这个长边再识别
# 入库照片被压到长边 1600，身份证背面「有效期限」那行字高只剩二十来像素，
# 整图识别必然掉字。所以先整图放大到 2200，再对关键字行单独裁剪放大重识别。
_ZOOM_LONG_EDGE = 2200
_ZOOM_MAX = 2.0
_RETRY_ZOOM = 4.0
_RETRY_MIN_H = 26          # 行高不足这个像素才值得放大重认（再高放大反而糊）            # 关键字行（期限/签发机关）裁剪后的放大倍数
_LAST_INFO: dict = {}      # 最近一次顶层识别明细（含 boxes），调试/复现用
_IN_RETRY = False          # 正在做行内放大重识别：防止层层递归
_NO_DUMP = False           # 增强图这类中间产物不留样，免得把用户原图挤掉
_RETRY_KEYS = ("期限", "有效", "签发", "出生")


# ---------------------------------------------------------------- 方向矫正
# 依次尝试的四个方向：原样 → 顺时针 90 → 180 → 270
_ORIENT_NAMES = ("NONE", "CLOCKWISE90_DEGREES",
                 "CLOCKWISE180_DEGREES", "CLOCKWISE270_DEGREES")

# 证件上几乎必然出现的词，命中越多说明方向越对
_OCR_HINTS = (
    "中华人民共和国", "居民身份证", "公民身份号码", "签发机关", "有效期限",
    "身份证", "姓名", "性别", "民族", "出生", "住址", "公安局",
    "护照", "驾驶证", "行驶证", "银行卡", "社会保障", "营业执照",
    "统一社会信用代码", "有效期",
)

_SCORE_GOOD = 30.0     # 真的读对了大约 50 分；碎字行也能刷到 15 分，不能当「已读对」


def _rot_enum(imaging, name: str):
    """取 BitmapRotation 枚举值；老绑定命名不同，取不到返回 None（退回不旋转）。"""
    rot = getattr(imaging, "BitmapRotation", None)
    if rot is None:
        return None
    cands = (name, name.replace("_DEGREES", ""), name.replace("_DEGREES", "_DEG"),
             "BitmapRotation_" + name)
    for cand in cands:
        v = getattr(rot, cand, None)
        if v is not None:
            return v
    return None


def _ocr_score(lines: list[str]) -> float:
    """给一次识别的结果打分：字越多、命中证件词越多、汉字占比越高越好。

    方向转错的图不是「零行」，而是几行碎字（「湘」「沣」这种），
    所以不能只看行数，得看读出来的是不是真正的证件文字。
    """
    if not lines:
        return 0.0
    txt = "".join(str(x or "") for x in lines).replace(" ", "").replace("\u3000", "")
    if not txt:
        return 0.0
    s = len(lines) * 1.0 + len(txt) * 0.02
    for kw in _OCR_HINTS:
        if kw in txt:
            s += 6.0
    hz = sum(1 for ch in txt if "\u4e00" <= ch <= "\u9fff")
    s += 6.0 * (hz / len(txt))
    return s

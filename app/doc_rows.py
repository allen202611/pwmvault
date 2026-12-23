"""证件类条目在列表屏上的展示口径（行徽标 / 第二行 / 字段行 / 搜索匹配）。

设计取舍：
    - 这里只放纯数据与几何常量，不直接持有 QPainter；绘制在 screen_list
      里按既有自绘风格接，老的 login / note / card 路径一点不动。
    - 证件名、字段名走 doc_types 自带的中英双值；本文件只补列表屏自己的
      小文案（词条登记在 lang_en_doclist.py）。
"""
from __future__ import annotations

import re

import doc_types
import i18n

# ---------------------------------------------------------------- 几何常量
BADGE_SIZE = 34            # 行左侧类型徽标（圆角块）
DOC_FIELD_H = 20           # 详情卡字段行高
DOC_COL_W = 316            # 详情卡字段列宽（两列）
DOC_THUMB = 64             # 详情卡照片缩略图边长
DOC_THUMB_GAP = 10
ROW_THUMB = 40             # 行上缩略图边长（listThumbs 开启时）


def lang() -> str:
    return i18n.get_lang()


def doc_vals(entry: dict) -> dict:
    """条目 → 字段值字典（证件类走 entry["doc"]，老三类走既有顶层字段）。"""
    return doc_types.doc_values(entry or {})


_BADGE_ZH = {
    "cn_id": "身份", "cn_passport": "护照", "cn_driver": "驾照",
    "cn_vehicle": "行驶", "cn_social": "社保", "cn_hk_mo_pass": "港澳",
    "cn_tw_pass": "赴台", "cn_taiwan_resident": "台胞", "cn_household": "户口",
    "cn_degree": "学历", "cn_gaokao": "高考", "cn_business_license": "执照",
    "cn_property": "房产", "cn_marriage": "结婚",
    "hk_id": "香港", "mo_id": "澳门", "hk_mainland_pass": "回乡",
    "tw_id": "台身", "tw_nhi": "健保", "tw_driver": "台驾",
    "tw_vehicle": "台行", "tw_passport": "台照", "tw_arc": "居留",
    "tw_ubn": "统编",
    "us_passport": "美护", "us_dl": "美驾", "us_state_id": "州证",
    "us_ssn": "SSN", "us_ein": "EIN", "us_itin": "ITIN",
    "us_medicare": "医保", "us_green_card": "绿卡",
    "eu_id": "欧证", "eu_dl": "欧驾", "eu_ehic": "欧保",
    "eu_residence": "居留", "iban": "IBAN", "eu_vat": "VAT",
    "uk_nino": "NI", "uk_passport": "英护", "ca_sin": "SIN",
    "intl_work": "证件",
}


def badge_text(t: str) -> str:
    """34px 徽标里压的字：中文取人工精简的两字；英文取各词首字母缩写。"""
    if lang() == "en":
        words = re.findall(r"[A-Za-z0-9]+", doc_types.label(t, "en"))
        abbr = "".join(w[0] for w in words if w)
        return (abbr[:3] or "?").upper()
    if t in _BADGE_ZH:
        return _BADGE_ZH[t]
    return doc_types.label(t, "zh")[:2]


def row_title(entry: dict, vals: dict) -> str:
    """主行标题：entry["title"] 非空用它，否则 doc_types.title_for 兜底。"""
    title = str((entry or {}).get("title") or "").strip()
    if title:
        return title
    return doc_types.title_for((entry or {}).get("template") or "", vals, lang())


def row_subline(t: str, vals: dict) -> str:
    """第二行：持有人 · 号码掩码（掩码走 doc_types.mask，只露末四位）。"""
    hf = doc_types.holder_field(t)
    nf = doc_types.number_field(t)
    holder = str(vals.get(hf) or "").strip() if hf else ""
    num = str(vals.get(nf) or "").strip() if nf else ""
    masked = doc_types.mask(t, nf, num) if nf else ""
    if holder and masked:
        return f"{holder} · {masked}"
    return holder or masked or "—"


def field_specs(t: str, vals: dict) -> list[dict]:
    """详情卡字段行数据：label / 原始值 / 掩码值 / 是否敏感 / 可否复制。

    显形由列表屏既有 show_revealed / _revealed_now 机制驱动，这里不算显形。
    """
    out: list[dict] = []
    for f in doc_types.fields(t):
        key = f["key"]
        raw = str(vals.get(key) or "")
        out.append({
            "key": key,
            "label": doc_types.field_label(t, key, lang()),
            "raw": raw,
            "masked": doc_types.mask(t, key, raw),
            "secret": bool(f["secret"]),
            "copyable": f.get("copy", "full") != "none",
        })
    return out


def match_entry(entry: dict, query: str) -> bool:
    """证件类搜索口径：类型名（中/英）+ 持有人 + 号码后四位 + 标签。

    绝不匹配号码全文；关键词按空格 / 逗号（含全角逗号）切分，逐个 in 命中
    才算全中。拼串用 doc_types.search_text，类型名在其上补上。
    """
    t = (entry or {}).get("template") or "login"
    hay = " ".join([
        doc_types.label(t, "zh"),
        doc_types.label(t, "en"),
        doc_types.search_text(entry),
    ]).lower()
    for kw in re.split(r"[\s,，]+", str(query or "").lower()):
        kw = kw.strip()
        if kw and kw not in hay:
            return False
    return True


# ---------------------------------------------------------------- 词条并入
_registered = False


def register_i18n() -> None:
    """把 lang_en_doclist 的 EN / RULES / SUBS 并入 i18n 词典（幂等）。

    i18n 主词典由 lang_en.py 动态并入其它分模块；本屏词条在屏模块加载时
    自行登记一次，不动 lang_en.py。
    """
    global _registered
    if _registered:
        return
    try:
        i18n._load_tables()
        import lang_en_doclist as mod

        i18n._DICT.update(dict(getattr(mod, "EN", {}) or {}))
        i18n._RULES.extend(list(getattr(mod, "RULES", []) or []))
        i18n._SUBS.extend(list(getattr(mod, "SUBS", []) or []))
    except Exception:
        pass
    _registered = True

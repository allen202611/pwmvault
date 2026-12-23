"""界面语言（中文 / English）。

设计取舍：
    这个程序的界面全部是 QPainter 直接画的字，没有 QLabel。
    所以在 QPainter.drawText 上做一层翻译，就能不改各屏代码实现双语，
    风险最小：词典里没有的句子原样保持中文，不会崩、不会串行。

    install()   —— 启动时装上补丁
    set_lang()  —— 切语言，写 %LOCALAPPDATA%\\PwmVault\\ui.json
    tr()        —— 翻译一句（词典命中 → 规则命中 → 原样返回）

语言存在 ui.json 而不是加密库里，因为锁屏要先显示，那时库还没解开。
"""

from __future__ import annotations

import json
import os

LANG = "zh"          # "zh" | "en"
_DICT: dict = {}
_RULES: list = []
_SUBS: list = []
# 收尾修单数：1 identities → 1 identity（英文里 1 不带 s）
_SINGLE = None
_installed = False


# ------------------------------------------------------------------ 偏好读写
def _pref_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PwmVault", "ui.json")


def get_pref(key: str, default=None):
    """读 ui.json 里的任意键（密码提示这类锁屏要用的东西存在这儿）。"""
    try:
        with open(_pref_path(), "r", encoding="utf-8") as f:
            data = json.load(f) or {}
        return data.get(key, default)
    except Exception:
        return default


def set_pref(key: str, value) -> None:
    p = _pref_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        data = {}
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f) or {}
            except Exception:
                data = {}
        data[key] = value
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def load_pref() -> str:
    global LANG
    code = "zh"
    try:
        with open(_pref_path(), "r", encoding="utf-8") as f:
            code = str((json.load(f) or {}).get("language") or "zh")
    except Exception:
        code = "zh"
    LANG = "en" if code.lower().startswith("en") else "zh"
    return LANG


def save_pref(code: str) -> None:
    p = _pref_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        data = {}
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f) or {}
            except Exception:
                data = {}
        data["language"] = "en" if str(code).lower().startswith("en") else "zh"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def set_lang(code: str) -> None:
    global LANG
    LANG = "en" if str(code).lower().startswith("en") else "zh"
    save_pref(LANG)


def get_lang() -> str:
    return LANG


def is_en() -> bool:
    return LANG == "en"


# ------------------------------------------------------------------ 翻译
def _load_tables() -> None:
    global _DICT, _RULES, _SUBS, _SINGLE
    if _DICT or _RULES or _SUBS:
        return
    try:
        import lang_en

        _DICT = dict(getattr(lang_en, "EN", {}) or {})
        _RULES = list(getattr(lang_en, "RULES", []) or [])
        _SUBS = list(getattr(lang_en, "SUBS", []) or [])
        _SINGLE = list(getattr(lang_en, "SINGLE", []) or [])
    except Exception:
        _DICT, _RULES, _SUBS, _SINGLE = {}, [], [], []


def tr(text):
    """把一句中文换成英文；非字符串、或词典没收录的，原样返回。

    顺序：整句精确 → 句内片段替换（SUBS，能处理「微信 · 1 个身份」这类拼串）
          → 整句正则（RULES）→ 单数收尾 → 原样
    """
    if LANG != "en" or not isinstance(text, str):
        return text
    _load_tables()
    hit = _DICT.get(text)
    if hit is not None:
        return hit
    out = text
    for pat, repl in _SUBS:
        out = pat.sub(repl, out)
    if out != text:
        hit = _DICT.get(out)
        if hit is not None:
            out = hit
    for pat, repl in _RULES:
        m = pat.fullmatch(out)
        if m:
            try:
                out = m.expand(repl)
            except Exception:
                pass
            break
    for pat, repl in (_SINGLE or []):
        out = pat.sub(repl, out)
    return out


# ------------------------------------------------------------------ 打补丁
def install() -> None:
    """在 QPainter.drawText 上挂翻译。幂等，可重复调用。"""
    global _installed
    if _installed:
        return
    try:
        from PySide6.QtGui import QPainter
        from PySide6.QtWidgets import QWidget
    except Exception:
        return

    orig_draw = QPainter.drawText

    def drawText(self, *args, **kwargs):   # noqa: N802  (Qt 原名)
        if LANG == "en":
            # drawText 的每个重载，文字都是唯一的那个 str 参数
            for i, a in enumerate(args):
                if isinstance(a, str):
                    t = tr(a)
                    if t != a:
                        args = args[:i] + (t,) + args[i + 1:]
                    break
        return orig_draw(self, *args, **kwargs)

    QPainter.drawText = drawText

    orig_title = QWidget.setWindowTitle

    def setWindowTitle(self, text):       # noqa: N802
        return orig_title(self, tr(text))

    QWidget.setWindowTitle = setWindowTitle

    # 输入框的占位提示是 Qt 自己画的，绕过 QPainter，得单独补
    try:
        from PySide6.QtWidgets import QLineEdit

        orig_ph = QLineEdit.setPlaceholderText

        def setPlaceholderText(self, text):   # noqa: N802
            return orig_ph(self, tr(text))

        QLineEdit.setPlaceholderText = setPlaceholderText
    except Exception:
        pass

    _installed = True

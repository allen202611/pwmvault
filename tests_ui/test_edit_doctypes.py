"""编辑页多模板支持：字段布局 / 校验错一次确认 / 落库结构 / 照片 / OCR 回填 / 词条。

沿用 tests_ui 现有风格：print ok/FAIL，最后打印「通过 N 项，失败 0 项」，失败 exit 1。

用法：
    set QT_QPA_PLATFORM=offscreen
    python tests_ui/test_edit_doctypes.py
"""
import os
import re
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "PwmVault"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-docui-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtGui import QColor, QImage          # noqa: E402
from PySide6.QtWidgets import QApplication       # noqa: E402

app = QApplication.instance() or QApplication([])

import doc_types                                  # noqa: E402
import photos                                     # noqa: E402
import screen_edit as SE                          # noqa: E402
import screen_ocr_confirm as OC                   # noqa: E402
import lang_en_docui                              # noqa: E402

OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


# ---------------------------------------------------------------- 合法身份证号
_W = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
_BODY = "11010119900307123"
_CHECK = "10X98765432"[_W and sum(int(_BODY[i]) * _W[i] for i in range(17)) % 11]
CN_ID = _BODY + _CHECK
_ok, _reason = doc_types.check_value("cn_id", "number", CN_ID)
chk("自测：算出的身份证号合法", _ok, _reason)

# ---------------------------------------------------------------- 1 布局：cn_id 单列/两列
panel = SE.EditPanel()
panel.set_type("cn_id")
active = panel._active_keys()
visible = [k for k, e in panel._edits.items() if not e.isHidden()]
fields = doc_types.fields("cn_id")
chk("可见输入框数 = 字段数 + tags", len(visible) == len(fields) + 1,
    (len(visible), len(fields)))

slots = [panel._slots[k] for k in active]
inside = all(s.left() >= SE.PANEL.left() and s.right() <= SE.PANEL.right() + 1
             for s in slots)
chk("每列宽度不越出 PANEL", inside,
    [(s.left(), s.right()) for s in slots][:3])

overlap = False
for i, a in enumerate(slots):
    for b in slots[i + 1:]:
        if a.intersects(b):
            overlap = True
chk("字段矩形互不相交", not overlap)

btns = [panel.TYPE_BTN, panel.DEL_BTN, panel.CANCEL_BTN, panel.OK_BTN]
chk("按钮都在面板内", all(SE.PANEL.contains(b) for b in btns),
    [(b.x(), b.y(), b.right(), b.bottom()) for b in btns])

# ---------------------------------------------------------------- 2 两列：x 起点差 ≈ 330
two = len(active) > 4
chk("cn_id 共 8 字段走两列", two, len(active))
xs = sorted({s.left() for s in slots})
chk("左右两列 x 起点差 ≈ 330", len(xs) == 2 and abs(xs[1] - xs[0] - 330) <= 10, xs)

# ---------------------------------------------------------------- 3 校验：合法即存 / 错一次确认
def fill_doc(p, number=CN_ID, holder="张三丰", birth="1990-03-07",
             issuer="北京市公安局", issue="2020-01-01", expiry="2040-01-01",
             notes=""):
    vals = {"number": number, "holder": holder, "birth": birth, "issuer": issuer,
            "issueDate": issue, "expiry": expiry, "notes": notes}
    for k, v in vals.items():
        ed = p._edits.get(k)
        if ed is not None:
            ed.setText(v)


sig = []
panel.submitted.connect(lambda e: sig.append(e))
fill_doc(panel)
panel._submit()
chk("合法号码第一次保存即发出", len(sig) == 1, panel._err)
entry = sig[0] if sig else {}
chk("证件落 template=cn_id", entry.get("template") == "cn_id")
chk("证件落 entry[doc].number", (entry.get("doc") or {}).get("number") == CN_ID,
    entry.get("doc"))
chk("expiresAt 是 ISO 日期", bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}",
                                                entry.get("expiresAt") or "")),
    entry.get("expiresAt"))

# 末位改错：第一次警告不拦死，第二次才真存
bad_last = "9" if CN_ID[-1] != "9" else "8"
bad_id = CN_ID[:-1] + bad_last
p2 = SE.EditPanel()
p2.set_type("cn_id")
fill_doc(p2, number=bad_id)
sig2 = []
p2.submitted.connect(lambda e: sig2.append(e))
p2._submit()
chk("错误号码第一次不发 submitted", len(sig2) == 0)
chk("副标题出现橙色警告", bool(p2._err) and p2._bad == "number", (p2._err, p2._bad))
p2._submit()
chk("第二次点保存才发出", len(sig2) == 1)
chk("警告过后照存号码", (sig2[0].get("doc") or {}).get("number") == bad_id)

# ---------------------------------------------------------------- 5 set_entry 回填往返
# login
login = {
    "id": "x1", "title": "Notion", "template": "login",
    "url": "https://notion.so", "account": "u@x.com", "password": "pw123456",
    "totp": "", "notes": "备注", "tags": ["工作"], "expiresAt": "2027-01-01",
}
p3 = SE.EditPanel()
p3.set_entry(login)
chk("login 标题回填", p3._edits["title"].text() == "Notion")
chk("login 账号回填", p3._edits["account"].text() == "u@x.com")
chk("login 备注回填", p3._edits["notes"].text() == "备注")
chk("login 标签回填", p3._edits["tags"].text() == "工作")
chk("login 到期日回填", p3._edits["expiresAt"].text() == "2027-01-01")
b3 = p3._build_entry()
chk("login 往返账号一致", b3["account"] == "u@x.com")
chk("login 往返到期日 ISO", b3["expiresAt"] == "2027-01-01")
chk("login 不留 doc 键", "doc" not in b3)

# card
card = {
    "id": "c1", "template": "card", "title": "招行卡",
    "card": {"bank": "招商银行", "number": "6225881234567890",
             "holder": "张三", "exp": "09/28", "cvv": "314"},
    "notes": "工资卡", "tags": ["常用"],
}
p4 = SE.EditPanel()
p4.set_entry(card)
chk("卡银行回填", p4._edits["card_bank"].text() == "招商银行")
chk("卡号回填", p4._edits["card_number"].text() == "6225881234567890")
chk("持卡人回填", p4._edits["card_holder"].text() == "张三")
chk("有效期回填", p4._edits["card_exp"].text() == "09/28")
chk("CVV 回填", p4._edits["card_cvv"].text() == "314")
b4 = p4._build_entry()
chk("卡往返 number", b4["card"]["number"] == "6225881234567890")
chk("卡往返 cvv", b4["card"]["cvv"] == "314")
chk("卡不进顶层账号", b4["account"] == "" and b4["password"] == "")

# doc 证件
doc_entry = {
    "id": "d1", "template": "cn_id", "title": "",
    "doc": {"number": CN_ID, "holder": "李四", "expiry": "2040-01-01"},
    "tags": ["常用"],
}
p5 = SE.EditPanel()
p5.set_entry(doc_entry)
chk("证件号码回填", p5._edits["number"].text() == CN_ID)
chk("证件持有人回填", p5._edits["holder"].text() == "李四")
b5 = p5._build_entry()
chk("证件往返 doc.number", b5["doc"]["number"] == CN_ID)
chk("证件往返 expiresAt", b5["expiresAt"] == "2040-01-01")

# ---------------------------------------------------------------- 6 照片
tmp = tempfile.mkdtemp(prefix="pwm-docui-img-")
big = os.path.join(tmp, "big.png")
img = QImage(3000, 2000, QImage.Format.Format_RGB32)
img.fill(QColor(20, 40, 90))
for y in range(0, 2000, 7):
    for x in range(0, 3000, 9):
        img.setPixelColor(x, y, QColor((x * 7) % 255, (y * 13) % 255, 120))
img.save(big, "PNG")

p6 = SE.EditPanel()
p6.set_type("cn_id")
SE.QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([big], ""))
p6._add_photos()
chk("加 1 张后 photo_count=1", photos.photo_count(p6._draft) == 1)
b6 = p6._build_entry()
chk("保存后 entry 带 photos", bool(b6.get("photos")))
chk("照片 bytes>0", (b6["photos"][0].get("bytes", 0)) > 0,
    b6["photos"][0].get("bytes"))

# 再加到 5 张，第 6 张被拒
for _ in range(5):
    p6._add_photos()
chk("最多存 5 张", photos.photo_count(p6._draft) == photos.MAX_PHOTOS,
    photos.photo_count(p6._draft))
chk("超限弹最多 5 张提示", any("最多 5 张" in m for m in p6._toasts), p6._toasts)

# 编辑老条目照片保留
p7 = SE.EditPanel()
p7.set_entry({"id": "keep", "template": "cn_id", "doc": {"number": CN_ID},
              "photos": b6["photos"]})
chk("回填时老照片保留", photos.photo_count(p7._draft) == len(b6["photos"]))

# ---------------------------------------------------------------- 7 OCR 确认
import ocr_extract                                   # noqa: E402

# 7a 不可用：点按钮只 toast 原因，不崩
ocr_extract.available = lambda: (False, "本机不支持自动识别，可手动填")
p8 = SE.EditPanel()
p8.set_type("cn_id")
photos.add_photo(p8._draft, big)
p8._open_ocr()
chk("OCR 不可用不崩", True)
chk("toast 出不可用原因", any("本机不支持自动识别" in m for m in p8._toasts),
    p8._toasts)

# 7b 可用：识别 → 写入表单回填，guess 标记在 holder 行
ocr_extract.available = lambda: (True, "")
ocr_extract.recognize = lambda b, lang="": (["110101199003071234", "张三"], "")
ocr_extract.extract = lambda t, lines: {
    "number": {"value": "110101199003071234", "guess": False},
    "holder": {"value": "张三", "guess": True},
}
p9 = SE.EditPanel()
p9.set_type("cn_id")
photos.add_photo(p9._draft, big)
p9._open_ocr()
app.processEvents()
ocr = p9._ocr
chk("确认面板进入 ready", ocr is not None and ocr._state == "ready",
    getattr(ocr, "_state", "none"))
chk("holder 行带猜的标记", ocr._results.get("holder", {}).get("guess") is True)
chk("number 行不是猜的", ocr._results.get("number", {}).get("guess") is False)
ocr._write()
chk("写入后号码回填", p9._edits["number"].text() == "110101199003071234")
chk("写入后持有人回填", p9._edits["holder"].text() == "张三")

# 空值不覆盖：已有值的字段不被空串顶掉
ocr2 = OC.OcrConfirmPanel(p9)
ocr2._type_id = "cn_id"
ocr2._state = "ready"
ocr2._results = {"number": {"value": "", "guess": False}}
ocr2._build_rows()
before = p9._edits["number"].text()
ocr2._write()
chk("空值不覆盖已填号码", p9._edits["number"].text() == before)

# ---------------------------------------------------------------- 8 词条覆盖
fixed = set(SE.T_UI.values()) | set(OC.T_UI.values())
fixed |= {"搜索类型…", "中国大陆", "台湾地区", "国际"}
literal = [s for s in fixed if "{" not in s]
missing = [s for s in literal if s not in lang_en_docui.EN]
chk("固定中文文案都有英文词条", not missing, missing)

rule_ok = any(pat.fullmatch("识别到 3 行") for pat, _ in lang_en_docui.RULES)
chk("行数句有规则翻译", rule_ok)

print("\n通过 %d 项，失败 %d 项" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)

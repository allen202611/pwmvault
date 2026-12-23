# -*- coding: utf-8 -*-
import io
import re

s = io.open(r"D:\PwmVault\repo\app\screen_list.py", encoding="utf-8").read()
for kw in ['"hist":', "expiresAt", "def _paint_", "ROW_H", "def _rows", "def _entry_count", "def _paint_detail", "def _paint_card_keys"]:
    idx = [m.start() for m in re.finditer(re.escape(kw), s)]
    print(kw, idx[:8])
print("lines", s.count("\n"))

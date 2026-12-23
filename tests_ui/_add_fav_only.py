import io

p = r"D:\PwmVault\repo\app\screen_list.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"


def rep(t, o, n):
    global s
    o, n = o.replace("\n", nl), n.replace("\n", nl)
    if o in s:
        s = s.replace(o, n, 1)
        print("OK-" + t)
    else:
        print("MISS-" + t)


rep("init",
    '''        self._query = ""''',
    '''        self._query = ""
        self._fav_only = False      # 只看收藏''')

# 过滤：只有收藏的组才留下
rep("rows",
    '''        for si, site in enumerate(self._sites):
            items = site["items"]
            if q:''',
    '''        for si, site in enumerate(self._sites):
            items = site["items"]
            if self._fav_only:
                items = [it for it in items if it.get("fav")]
                if not items:
                    continue
            if q:''')

rep("count",
    '''        n = 0
        for site in self._sites:
            for it in site["items"]:
                if not q:
                    n += 1''',
    '''        n = 0
        for site in self._sites:
            for it in site["items"]:
                if self._fav_only and not it.get("fav"):
                    continue
                if not q:
                    n += 1''')

rep("sites",
    '''        n = 0
        for site in self._sites:
            if (q in site["name"].lower() or q in site["domain"].lower()''',
    '''        n = 0
        for site in self._sites:
            if self._fav_only and not any(it.get("fav") for it in site["items"]):
                continue
            if (q in site["name"].lower() or q in site["domain"].lower()''')

# 搜索槽右侧读数：只看收藏时标亮成 "★ 03"
rep("readout",
    '''        # 右上角读数
        p.setFont(font_num(11))
        p.setPen(C_TEXT_OFF)
        p.drawText(SEARCH.adjusted(0, 0, -14, 0),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   f"{self._entry_count():02d}")''',
    '''        # 右上角读数：只看收藏时换成琥珀色的 ★
        p.setFont(font_num(11, 700 if self._fav_only else 400))
        p.setPen(QColor("#D9A441") if self._fav_only else C_TEXT_OFF)
        _ro = (f"★ {self._entry_count():02d}" if self._fav_only
               else f"{self._entry_count():02d}")
        p.drawText(SEARCH.adjusted(0, 0, -14, 0),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, _ro)''')

# 快捷键
rep("key",
    '''        elif key == Qt.Key.Key_D and e.modifiers() & Qt.KeyboardModifier.ControlModifier:''',
    '''        elif (key == Qt.Key.Key_D
              and e.modifiers() & Qt.KeyboardModifier.ControlModifier
              and e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self._toggle_fav_only()             # Ctrl+Shift+D 只看收藏
        elif key == Qt.Key.Key_E and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._toggle_all_groups()           # Ctrl+E 全展开 / 全折叠
        elif key == Qt.Key.Key_D and e.modifiers() & Qt.KeyboardModifier.ControlModifier:''')

rep("meth",
    '''    def _sync_totp_timer(self) -> None:''',
    '''    def _toggle_fav_only(self) -> None:
        self._fav_only = not self._fav_only
        self._reconcile_selection()
        self.update()
        if self._fav_only:
            n = self._entry_count()
            self.toast(f"只看收藏（{n} 条）· 再按 Ctrl+Shift+D 看全部" if n
                       else "还没有收藏 · Ctrl+D 能把选中的那条收进来")
        else:
            self.toast("显示全部条目")

    def _toggle_all_groups(self) -> None:
        want = not all(s["expanded"] for s in self._sites) if self._sites else True
        for s in self._sites:
            s["expanded"] = want
        self._reconcile_selection()
        self.update()
        self.toast("全部展开" if want else "全部折叠")

    def _sync_totp_timer(self) -> None:''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

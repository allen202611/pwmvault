import io

p = r"D:\PwmVault\repo\app\screen_trash.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"

def rep(tag, old, new):
    global s
    o, n = old.replace("\n", nl), new.replace("\n", nl)
    if o in s:
        s = s.replace(o, n, 1)
        print("OK-" + tag)
    else:
        print("MISS-" + tag)

rep("const",
    """RESTORE_W, RESTORE_H = 96, 40""",
    """RESTORE_W, RESTORE_H = 96, 40
DEL_W = 84               # 单条「彻底删」，放在「恢复」左边""")

rep("state",
    """        self._armed = 0.0
        self._msg = \"\"""",
    """        self._armed = 0.0
        self._armed_one = None   # 等二次确认的那条 entry id
        self._armed_one_at = 0.0
        self._msg = \"\"""")

rep("rect",
    """    def _hit_row(self, pos) -> int:""",
    """    def _del_rect(self, i: int) -> QRect:
        r = self._row_rect(i)
        return QRect(r.right() - 12 - RESTORE_W - 10 - DEL_W, r.top() + 12, DEL_W, RESTORE_H)

    def _hit_row(self, pos) -> int:""")

rep("purge_one",
    """    def purge_all(self) -> tuple[bool, str]:""",
    """    def purge_one(self, entry_id: str) -> tuple[bool, str]:
        \"\"\"一条彻底删掉，不进回收站了。返回 (成功, 人话)。\"\"\"
        if self._vault is None or self._vault.data is None:
            return False, "库还没解锁"
        trash = self._vault.data.get("trash") or []
        target = next((e for e in trash if e.get("id") == entry_id), None)
        if target is None:
            return False, "这条已经不在回收站了"
        trash[:] = [e for e in trash if e.get("id") != entry_id]
        self._vault.save()
        try:
            self._vault.audit("purge", target.get("title", ""), "ok")
        except Exception:
            pass
        self._scroll = min(self._scroll, self._max_scroll())
        return True, f"已彻底删掉「{target.get('title', '') or '未命名'}」"

    def purge_all(self) -> tuple[bool, str]:""")

rep("mouse",
    """        i = self._hit_row(p)
        if i >= 0 and self._btn_rect(i).contains(p):
            ent = self.rows()[self._scroll + i]
            ok, msg = self.restore(str(ent.get("id")))
            self._say(msg, not ok)
            if ok:
                self.restored.emit(str(ent.get("id")))
            return""",
    """        i = self._hit_row(p)
        if i >= 0 and self._btn_rect(i).contains(p):
            ent = self.rows()[self._scroll + i]
            ok, msg = self.restore(str(ent.get("id")))
            self._say(msg, not ok)
            if ok:
                self.restored.emit(str(ent.get("id")))
            return
        if i >= 0 and self._del_rect(i).contains(p):
            ent = self.rows()[self._scroll + i]
            eid = str(ent.get("id"))
            now = time.time()
            if self._armed_one == eid and self._armed_one_at > now:
                self._armed_one = None
                ok, msg = self.purge_one(eid)
                self._say(msg, not ok)
                if ok:
                    self.purged.emit()
            else:
                if self._armed_one:
                    self._say("已换成这一条，再点一次才删", True)
                self._armed_one = eid
                self._armed_one_at = now + 3
                self._say("再点一次就彻底删掉，不能恢复", True)
            return""")

rep("paint",
    """                b = self._btn_rect(i)
                paint_panel(p, b, radius=3, base_hex="#232A25")
                paint_glow_line(p, b.left() + 2, b.top() + 8, b.left() + 2, b.bottom() - 8,
                                C_GLOW, width=2, spread=8)
                p.setFont(font_ui(15, 700))
                p.setPen(C_GLOW)
                p.drawText(b, Qt.AlignmentFlag.AlignCenter, "恢复")""",
    """                b = self._btn_rect(i)
                paint_panel(p, b, radius=3, base_hex="#232A25")
                paint_glow_line(p, b.left() + 2, b.top() + 8, b.left() + 2, b.bottom() - 8,
                                C_GLOW, width=2, spread=8)
                p.setFont(font_ui(15, 700))
                p.setPen(C_GLOW)
                p.drawText(b, Qt.AlignmentFlag.AlignCenter, "恢复")

                armed_one = (self._armed_one == str(ent.get("id"))
                             and self._armed_one_at > time.time())
                d = self._del_rect(i)
                paint_panel(p, d, radius=3, base_hex="#2E2020" if armed_one else "#1E2226")
                p.setFont(font_ui(14, 700 if armed_one else 600))
                p.setPen(C_GLOW_RED if armed_one else C_DANGER)
                p.drawText(d, Qt.AlignmentFlag.AlignCenter,
                           "确认删？" if armed_one else "彻底删")""")

rep("sub_width",
    """                p.drawText(QRect(r.left() + 16, r.top() + 10, r.width() - 140, 22),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)""",
    """                p.drawText(QRect(r.left() + 16, r.top() + 10, r.width() - 208, 22),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)""")

rep("sub_width2",
    """                p.drawText(QRect(r.left() + 16, r.top() + 34, r.width() - 140, 20),""",
    """                p.drawText(QRect(r.left() + 16, r.top() + 34, r.width() - 208, 20),""")

io.open(p, "w", encoding="utf-8", newline="").write(s)

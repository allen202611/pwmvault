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


# 无命中 / 只看收藏但一条都没收藏：说清楚是哪一种，别只写"没有匹配的条目"
rep("nohit",
    '''            q = self._query.strip()
            cy = VIEW.center().y()
            p.setFont(font_ui(15, 800))
            p.setPen(C_TEXT_DIM)
            p.drawText(QRect(ROWS_X, cy - 34, ROWS_W, 30),
                       Qt.AlignmentFlag.AlignCenter,
                       f"没有匹配「{q}」的条目" if q else "没有匹配的条目")
            if q:
                p.setFont(font_ui(12))
                p.setPen(C_TEXT_OFF)
                p.drawText(QRect(ROWS_X, cy + 2, ROWS_W, 22),
                           Qt.AlignmentFlag.AlignCenter,
                           "Esc 清空搜索" if self._search_focus else "点搜索框改词，或 Esc 回锁屏")
            return''',
    '''            q = self._query.strip()
            cy = VIEW.center().y()
            p.setFont(font_ui(15, 800))
            p.setPen(C_TEXT_DIM)
            if q:
                head = f"没有匹配「{q}」的条目"
            elif self._fav_only:
                head = "还没有收藏"
            else:
                head = "没有匹配的条目"
            p.drawText(QRect(ROWS_X, cy - 34, ROWS_W, 30),
                       Qt.AlignmentFlag.AlignCenter, head)
            p.setFont(font_ui(12))
            p.setPen(C_TEXT_OFF)
            if q:
                hint = "Esc 清空搜索" if self._search_focus else "点搜索框改词，或 Esc 回锁屏"
            elif self._fav_only:
                hint = "选中一条按 Ctrl+D 收进来 · Ctrl+Shift+D 看全部"
            else:
                hint = ""
            if hint:
                p.drawText(QRect(ROWS_X, cy + 2, ROWS_W, 22),
                           Qt.AlignmentFlag.AlignCenter, hint)
            return''')

io.open(p, "w", encoding="utf-8", newline="").write(s)

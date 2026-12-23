import io

def patch(path, pairs):
    s = io.open(path, encoding="utf-8").read()
    nl = "\r\n" if "\r\n" in s else "\n"
    for tag, old, new in pairs:
        o, n = old.replace("\n", nl), new.replace("\n", nl)
        if o in s:
            s = s.replace(o, n, 1)
            print("OK-" + tag)
        else:
            print("MISS-" + tag)
    io.open(path, "w", encoding="utf-8", newline="").write(s)

patch(r"D:\PwmVault\repo\app\screen_settings.py", [
    ("load",
     """        self._values["autostart"] = bool(autostart)
        self.update()""",
     """        self._values["autostart"] = bool(autostart)
        self._values["hotkey"] = bool(s.get("hotkey"))
        self.update()"""),
])

patch(r"D:\PwmVault\repo\app\main.py", [
    ("boot",
     """    # 托盘 + 单实例唤醒""",
     """    # 锁定快捷键（设置里开了才占）
    try:
        win.apply_hotkey(bool((vault.data or {}).get("settings", {}).get("hotkey"))
                         if vault is not None and vault.unlocked else False)
    except Exception:
        pass

    # 托盘 + 单实例唤醒"""),
])

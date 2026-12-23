import io

s = io.open(r"D:\PwmVault\repo\app\screen_list.py", encoding="utf-8").read().splitlines()
keys = ["copy_account", "def _entry_id", "totp", "Signal(", "def set_data", "def _selected", '"user":']
for i, l in enumerate(s, 1):
    if any(k in l for k in keys):
        print(i, l)

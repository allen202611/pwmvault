"""英文文案表（中文原文 → English）。

维护约定：
    键一律写界面上原样的中文（连空格、标点都照抄），改字要同步改这里。
    带数字的句子放不进字典，写在 RULES 里用正则处理（顺序从上到下，先具体后笼统）。
    没收录的句子在英文模式下保持中文 —— 宁可露中文，也不许翻错意思。
"""

import re

EN = {
    # ---------------- 品牌与通用 ----------------
    "密码保险柜": "Password Vault",
    "密码保险柜 Password Vault": "Password Vault",
    "密码保险柜 · 全局操作": "Password Vault · global actions",
    "本地加密 · 不联网": "LOCAL ENCRYPTION · OFFLINE",
    "未联网": "OFFLINE",
    "设置": "Settings",
    "全部存在本机加密库里，不联网": "Everything stays in the local encrypted vault",
    "取消": "Cancel",
    "保存": "Save",
    "打开": "Open",
    "看看": "Look",
    "修改": "Change",
    "关闭": "Close",
    "返回": "Back",
    "完成": "Done",
    "确定": "OK",
    "是": "Yes",
    "否": "No",
    "开": "On",
    "关": "Off",
    "复制": "Copy",
    "删除": "Delete",
    "恢复": "Restore",
    "清空": "Clear",
    "重试": "Retry",
    "刷新": "Refresh",
    "添加": "Add",
    "新增": "New",
    "编辑": "Edit",
    "生成": "Generate",
    "名称": "Name",
    "账号": "Account",
    "密码": "Password",
    "备注": "Notes",
    "网站": "Website",
    "标题": "Title",
    "状态": "Status",
    "详情": "Details",
    "密钥": "Secret",
    "卡片": "Card",
    "应用": "App",
    "本机": "local",
    "(未命名)": "(untitled)",

    # ---------------- 锁屏 ----------------
    "READY · 等待主密码": "READY · WAITING FOR MASTER PASSWORD",
    "解 锁": "UNLOCK",
    "解锁": "Unlock",
    "大写锁定开着 · 密码会被输成大写": "CAPS LOCK ON · PASSWORD WILL BE UPPERCASE",
    "Ctrl+V 粘贴 · Esc 清空 · 连续错 3 次停手":
        "Ctrl+V paste · Esc clear · 3 wrong tries and it backs off",
    "输入主密码": "Master password",
    "请输入主密码": "Please enter your master password",
    "主密码不对": "Wrong master password",
    "主密码已错 3 次": "3 wrong master passwords",
    "库状态": "VAULT",
    "上次备份": "LAST BACKUP",
    "自动锁定": "AUTO LOCK",
    "已锁定": "LOCKED",
    "已解锁": "UNLOCKED",
    "已锁": "LOCKED",
    "未解锁": "LOCKED",
    "Argon2id · 本机": "Argon2id · local",

    # ---------------- 设置 ----------------
    "界面语言": "Language",
    "切换后立即生效，重启也记得":
        "Takes effect at once and is remembered after restart",
    "中文": "Chinese",
    "这么久没操作就回锁屏": "Return to the lock screen after this idle time",
    "分钟": "min",
    "剪贴板清除": "Clear clipboard",
    "复制密码后自动清空": "Wipe the clipboard this long after copying",
    "秒": "s",
    "生成密码长度": "Generated length",
    "编辑页点「生成」时给几位":
        "How many characters the Generate button produces",
    "位": "chars",
    "开机自启": "Start with Windows",
    "登录 Windows 后自动启动": "Launch automatically after you sign in",
    "锁定快捷键": "Lock hotkey",
    "任何程序里按 Ctrl+Alt+P 回锁屏": "Press Ctrl+Alt+P anywhere to lock",
    "主密码": "Master password",
    "改完旧密码立刻失效": "The old one stops working immediately",
    "导入导出": "Import / export",
    "导出加密备份，或从别的库合并": "Export an encrypted backup, or merge another vault",
    "回收站": "Trash",
    "删掉的先存这儿，能恢复": "Deleted items wait here and can be restored",
    "安全检查": "Security check",
    "弱密码、重复、到期、一年没改都会列出来":
        "Weak, reused, expiring and stale passwords are all listed",
    "备份与恢复": "Backup & restore",
    "按次、按天、按周一共 0 份": "No backups yet (per-run, daily, weekly)",
    "局域网同步": "LAN sync",
    "同一个路由器里的机器，配对码对上就能互传":
        "Two machines on one router swap data once paired",
    "支持作者": "Support the author",
    "打赏不解锁任何功能，全功能永久免费":
        "Tips unlock nothing — every feature is free forever",
    "设置已保存": "Settings saved",

    # ---------------- 列表屏 ----------------
    "搜索站点或账号": "Search sites or accounts",
    "还没有存过东西": "Nothing stored yet",
    "先建一个站点，再把账号放进去": "Create a site first, then put your account in it",
    "新建站点": "New site",
    "新建": "New",
    "新建条目": "New entry",
    "打开网站": "Open site",
    "一键填入": "Fill",
    "复制密码": "Copy password",
    "复制账号": "Copy account",
    "复制验证码": "Copy code",
    "编辑这条": "Edit entry",
    "删除（可恢复）": "Delete (restorable)",
    "立刻备份": "Back up now",
    "锁定": "Lock",
    "站点": "Site",
    "条目": "Entries",
    "显示全部条目": "Show all entries",
    "全部展开": "Expand all",
    "全部折叠": "Collapse all",
    "先选一条再复制": "Select an entry first",
    "这条没记账号": "No account saved for this entry",
    "可编辑 · F2": "Editable · F2",
    "未选中条目": "No entry selected",
    "点一下复制": "Click to copy",
    "点一下显形": "Click to reveal",
    "还没有收藏": "No favourites yet",
    "还没有收藏 · Ctrl+D 能把选中的那条收进来":
        "No favourites yet — Ctrl+D adds the selected one",
    "这个站点里没有条目": "This site has no entries",
    "这个站点没记网址，打不开": "This site has no URL saved",
    "没有匹配的条目": "No matching entries",
    "Esc 清空搜索": "Esc clears the search",
    "点搜索框改词，或 Esc 回锁屏":
        "Click the search box to edit, or Esc to lock",
    "选中一条按 Ctrl+D 收进来 · Ctrl+Shift+D 看全部":
        "Ctrl+D adds one · Ctrl+Shift+D shows all",
    "收藏": "Favourite",
    "取消收藏": "Unfavourite",
    "只看收藏": "Favourites only",
    "收起这一组": "Collapse this group",
    "展开这一组": "Expand this group",
    "这是演示数据，没有真实账号": "Demo data — no real accounts",
    "这是演示数据，没有真实密码": "Demo data — no real passwords",
    "↑↓ 选择 · Enter 密码 · Ctrl+Shift+C 账号 · Ctrl+Shift+V 填入 · Esc 返回":
        "↑↓ select · Enter password · Ctrl+Shift+C account · Ctrl+Shift+V fill · Esc back",
    "刚刚": "just now",
    "弱": "Weak",
    "中": "Fair",
    "较强": "Strong",
    "强": "Strong",
    "默认": "Default",

    # ---------------- 新建 / 编辑 ----------------
    "保存条目": "Save entry",
    "站点名称": "Site name",
    "用户名 / 邮箱": "Username / email",
    "密码（留空则保持原样）": "Password (leave blank to keep)",
    "动态码密钥（可选）": "TOTP secret (optional)",
    "网址（可选）": "URL (optional)",
    "备注（可选）": "Notes (optional)",
    "生成一个强密码": "Generate a strong password",
    "必填": "Required",
    "站点不能为空": "Site name is required",
    "已保存": "Saved",
    "保存失败": "Save failed",

    # ---------------- 提示 ----------------
    "库已锁": "Vault locked",
    "库已锁定": "Vault is locked",
    "请先解锁": "Unlock first",
    "剪贴板已清空": "Clipboard cleared",
    "已复制": "Copied",
    "已复制，30 秒后清空": "Copied · clipboard clears in 30 s",
    "三条错就停手，稍后再试": "Three failures — try again later",
    "确定删掉？": "Delete this entry?",

    # ---------------- 多库 · 库身份 ----------------
    "库名字与颜色": "Vault name & color",
    "只显示在解锁后的列表屏 · 库文件名和锁屏上不出现":
        "Shown only after unlock · file name and lock screen reveal nothing",
    "谁在用这个保险柜": "Who uses this vault",
    "例：雷旭 · 留空就是「我的保险柜」": "e.g. Lei · empty means \"My vault\"",
    "标识颜色": "Badge color",
    "我的保险柜": "My vault",
    "＋ 新建一个保险柜（给家里另一个人用）":
        "+ New vault (for someone else in the house)",
}

# 各面板的界面字（第二轮补齐：安全检查 / 导入导出 / 局域网 / 备份 / 回收站 / 支持 / 表单 / 历史 / 主密码）
EN.update({
    # ---- 安全检查 ----
    "安全检查": "Security check",
    "逐条看看": "Go through them",
    "点一条就回列表选中它": "Click one to select it back in the list",
    "到期": "Expiring",
    "已过期": "Expired",
    "快到期": "Expiring soon",
    "过期或 30 天内": "Expired or <=30 d",
    "弱密码": "Weak",
    "多处重复": "Reused",
    "一年没改": "Stale 1y",
    "强度不够": "Too weak",
    "一泄全露": "All exposed at once",
    "建议换掉": "Consider changing",
    "这一遍没什么可挑的": "Nothing to fix this round",
    "没有弱密码、没有重复，也没到期的": "No weak, reused or expiring passwords",
    "同一密码用在 ": "Same password used in ",
    " 处": " places",
    "看了 ": "Checked ",
    " 条，": " · ",
    " 条值得动一下；都在本机算，不上传": " to fix - all local, nothing uploaded",

    # ---- 存放与备份 ----
    "存放与备份": "Backup files",
    "回收站 ": "Trash ",
    "· 共 ": "· total ",
    "共 ": "total ",
    "导出的文件没有主密码照样打不开；合并时同 id 取新的、重复的跳过":
        "An exported file stays sealed without the master password; "
        "merging keeps the newer one and skips duplicates",
    "导出的是加密信封原件；导入只做加法，不删你已有的条目":
        "Export copies the encrypted file as-is; import only adds, never deletes",
    "导出加密备份": "Export encrypted backup",
    "从备份导入并合并": "Import & merge a backup",
    "导入并合并": "Import & merge",
    "校验并合并": "Verify & merge",
    "这个备份的主密码": "Password of this backup",
    "那份备份当时的主密码": "That backup’s master password",
    "备份的主密码\u3000必填": "Backup password · required",
    "合并完成": "Merge finished",
    "CSV 里同站点同账号的会跳过，不覆盖你库里已有的密码":
        "Same site + account in the CSV are skipped — existing passwords are kept",
    "重复的按「标题 + 目标」判，同 id 取更新时间新的那份":
        "Duplicates matched by title + target; newer wins for the same id",
    "还没有滚动备份 · 每次保存自动留一份":
        "No backups yet · one is kept on every save",
    "新进来的": "Added",
    "换成了新的那份": "Updated",
    "重复或更旧": "Skipped (duplicate or older)",
    "对方独有的一条": "Only in that vault",
    "信封不对": "Bad envelope",
    "选备份文件，或浏览器导出的 CSV": "Pick a backup file or a browser CSV",
    "已导出 ": "Exported ",
    " · 本地一条都没少": " · nothing removed locally",
    "来自 ": "From ",
    "一共 ": "Total ",
    " 份 · 最近 ": " backups · newest ",

    # ---- 局域网同步 ----
    "局域网同步": "LAN sync",
    "只在同一个路由器里传，抓包也只是密文":
        "Same router only — even sniffed traffic is ciphertext",
    "这台机器": "This device",
    "接收其它机器": "Accept other devices",
    "自动同步": "Auto sync",
    "加入": "Add",
    "扫描局域网": "Scan LAN",
    "正在扫描…": "Scanning…",
    "还没找到别的机器": "No other device found yet",
    "对方也打开这个面板、开着「接收」，再点扫描":
        "Open this panel on the other device, turn Accept on, then scan",
    "同步": "Sync",
    "同步中": "Syncing",
    "正在喊话…": "Calling out…",
    "配对码 ": "Pair code ",
    "收起": "Hide",
    "显示": "Show",
    "打开": "Turn on",
    "关掉": "Turn off",
    "已开启 · 关掉": "On · turn off",
    "开着 · 关掉": "On · turn off",
    "还没同步过": "Never synced",
    "它没冒出来？直接填 IP 也一样能同步":
        "Not showing up? Typing the IP works just as well",
    "先填对方 IP": "Enter the other IP first",
    "这台已经在列表里了": "Already in the list",
    "先解锁再同步": "Unlock first to sync",
    "先解锁再开接收": "Unlock first to accept",
    "对方没给回数据": "The other side sent nothing back",
    "这边已锁定，这次同步没落到库里":
        "Locked here — this sync was not saved",
    "合并失败：": "Merge failed: ",
    "同步出错：": "Sync error: ",
    "端口 ": "Port ",
    " 起不来：": " failed to start: ",
    "找到 ": "Found ",
    " 台": " devices",
    "加了 ": "Added ",
    " 台在列表里": " in the list",
    "开了：库一改就推给 ": "On: pushes every change to ",
    "库一改就推给 ": "Pushes every change to ",
    "关着：只有你点「同步」才推": "Off: only pushes when you press Sync",
    "关了：只有你点同步才推": "Off: only pushes when you press Sync",
    "开了：还没配过对，先同步一台": "On, but not paired yet — sync one device first",
    "占 ": "Uses ",
    " · 首次会弹一次防火墙，点「允许」":
        " · Windows Firewall asks once, click Allow",
    "已在 ": "Listening on ",
    " 等别的机器来同步": " waiting for other devices",
    "正在和 ": "Talking to ",
    " 对…": "…",
    "没扫到。确认对方也在这个界面、并开了「接收」":
        "Nothing found. Check the other device has this open with Accept on",
    "对方的 IP，例如 192.168.1.23": "Other device IP, e.g. 192.168.1.23",
    "已经不再接收别的机器": "No longer accepting other devices",

    # ---- 备份与恢复 ----
    "备份与恢复": "Backup & restore",
    "还没有备份": "No backups yet",
    "还没有备份，点左下角先备一份": "No backups yet — press Back up now",
    "立刻备份": "Back up now",
    "确认恢复": "Confirm restore",
    "确认恢复？": "Restore now?",
    "恢复": "Restore",
    "滚动": "Rolling",
    "每天": "Daily",
    "每周": "Weekly",
    "最近 10 次保存": "Last 10 saves",
    "留 30 天": "Keep 30 days",
    "留 8 周": "Keep 8 weeks",
    "已备份一份": "Backed up",
    "恢复取消了": "Restore cancelled",
    "别的主密码": "Another master password",
    "要主密码": "Password needed",
    "没有等待中的恢复": "No pending restore",
    "先输入那份备份当时的主密码":
        "Enter the master password that backup used",
    "空密码": "Empty password",
    "输完按回车确认；Esc 取消": "Enter to confirm · Esc to cancel",
    "↓ 还有 ": "↓ ",
    " 份，滚轮往下翻": " more · scroll down",
    "要恢复的是 ": "Restoring ",
    " 那份（": " (",
    "），会覆盖现在的库": ") — it overwrites the current vault",
    "再点一次就用 ": "Press again to overwrite with ",
    " 那份覆盖现在这条库": "",
    "库还没解锁": "Vault not unlocked",
    "这一行已经不在了": "That row is gone",

    # ---- 回收站 ----
    "回收站": "Trash",
    "这条已经不在回收站了": "Not in the trash any more",
    "这条本来就在列表里，已从回收站移除":
        "Already in the list — removed from trash",
    "已恢复「": "Restored “",
    "已彻底删掉「": "Deleted for good “",
    "回收站本来就是空的": "The trash was already empty",
    "已彻底清掉 ": "Permanently deleted ",
    " 条，找不回来了": " entries — unrecoverable",
    "删掉的先放这儿，一共 ": "Deleted items land here · ",
    " 条；恢复就回列表": " in total · restore puts them back",
    "回收站是空的": "The trash is empty",
    "确认清空？": "Empty the trash?",
    "清空回收站": "Empty trash",
    "再点一次就彻底删掉，不能恢复": "Press again to delete for good",
    "已换成这一条，再点一次才删": "Now on this one — press again to delete",
    " · 删于 ": " · deleted ",
    "确认删？": "Delete for good?",
    "彻底删": "Delete for good",
    " 条": " entries",

    # ---- 支持作者 ----
    "支持作者": "Support the author",
    "打赏不解锁任何功能 · 全功能永久免费":
        "Tips unlock nothing · every feature is free forever",
    "这个程序不联网、不注册、不收集数据，也没有服务器要养。":
        "No network, no sign-up, no data collection, no servers to pay for.",
    "愿意就请我喝杯咖啡；不打赏，功能一样不少，也不催。":
        "Buy me a coffee if you feel like it; skip it and nothing is missing.",
    "点链接那格可复制，点按钮交给浏览器打开":
        "Tap the link to copy it, or tap the button to open it in your browser",
    "这个入口没通过校验，已停用": "This entry failed verification and is disabled",
    "没有捐赠链接（只放收款码也行）": "No donation link (a QR code alone is fine)",
    "打开捐赠页": "Donation page",
    "收款码还没放进来": "No QR code bundled yet",
    "链接与收款码在构建时就带摘要，被改过这里会直接停用；从商店装的版本整包由系统按哈希校验，改一个文件就装不上。":
        "Links and the QR carry a build-time digest; if altered, this disables itself. "
        "Store installs are hash-checked as a whole — change one file and it will not install.",
    "入口校验：": "Entry check: ",
    "入口校验：未配置（这个入口已停用）": "Entry check: not configured (disabled)",
    "（这个入口已停用）": " (entry disabled)",
    "未配置": "not configured",
    "摘要不符": "Digest mismatch",
    "缺少摘要": "Digest missing",
    "已交给系统浏览器": "Opened in your browser",
    "链接已复制": "Link copied",
    "入口未通过校验，已停用": "Entry failed verification and is disabled",
    "没有可打开的链接，看下面的收款码": "No link to open — see the QR below",
    "没有可打开的链接": "No link to open",

    # ---- 新建 / 编辑条目 ----
    "新建条目": "New entry",
    "编辑条目": "Edit entry",
    "站点 / 名称": "Site / name",
    "例：Notion": "e.g. Notion",
    "网址": "URL",
    "例：https://notion.so/login": "e.g. https://notion.so/login",
    "手机号 / 邮箱 / 用户名": "Phone / email / username",
    "留空也行，点「生成」": "Blank is fine — press Generate",
    "两步验证密钥": "2FA secret",
    "可选：base32 密钥，或 otpauth:// 链接":
        "Optional: base32 secret or otpauth:// link",
    "到期日": "Expires",
    "可选：2027-01-01，写日期就会提醒你换密码":
        "Optional: e.g. 2027-01-01",
    "放一句提醒，别放密码": "A hint, never the password",
    "生成": "Generate",
    "站点 / 名称不能空着": "Site / name cannot be empty",
    "密钥不对：应填 base32（如 JBSWY3DPEHPK3PXP）":
        "Bad secret: use base32 (e.g. JBSWY3DPEHPK3PXP)",
    "到期日要写成 2027-01-01 这样（或留空）":
        "Date must look like 2027-01-01 (or stay empty)",
    "改完点保存，本机上立刻生效": "Hit Save and it applies locally at once",
    "存进本机加密库，不联网、不上传":
        "Saved into the local encrypted vault — no network, no upload",
    "确认删除": "Confirm delete",
    "删除": "Delete",
    "太弱": "Too weak",
    "一般": "Fair",
    "很强": "Very strong",
    "未命名": "Untitled",
    "\u3000必填": " · required",

    # ---- 密码历史 ----
    "密码历史": "Password history",
    "」改过 ": " changed ",
    " 次密码；旧的留着，改错时能翻回来":
        " times · old ones kept in case you need to roll back",
    "这条还没改过密码": "No password change yet",
    "在编辑面板换一次密码，旧的就会记到这里":
        "Change the password once and the old one shows up here",
    "旧密码也在这本库里，跟着库一起加密":
        "Old passwords live in the same vault, encrypted with it",
    "   ·   最近一次": "   ·   latest",

    # ---- 主密码 ----
    "当前主密码": "Current master password",
    "现在用的那个": "The one you use now",
    "新主密码": "New master password",
    "至少 8 位": "At least 8 characters",
    "再输一次": "Repeat",
    "和新密码保持一致": "Must match",
    "至少 8 位，忘了打不开": "At least 8 chars — lose it and you are locked out",
    "和上面保持一致": "Match the one above",
    "忘了打不开，也找不回；建议记在只有你知道的地方":
        "Lose it and it cannot be recovered — keep it somewhere only you know",
    "建库并使用": "Create and use",
    "新密码不写进任何日志，忘了没法找回":
        "Never written to logs; unrecoverable if forgotten",
    "确认修改": "Confirm change",
    "密码至少 8 位": "At least 8 characters",
    "两次输入不一致": "The two entries differ",
    "第一次用 · 设定主密码": "First run · set your master password",
    "只存在这台机器上，不上传、不联网":
        "Lives only on this machine — no upload, no network",
    "改主密码": "Change master password",
    "整库重新加密，改完旧密码立刻失效":
        "Re-encrypts everything; the old one stops working at once",
    "正在处理…": "Working…",
    "先输当前主密码": "Enter the current master password first",
    "新密码和原来一样": "New password equals the old one",
    "正在建库…": "Creating the vault…",
    "正在重新加密整库，请稍等…": "Re-encrypting the vault, one moment…",
    "大写锁定开着 · 主密码会被输成大写":
        "CAPS LOCK ON · MASTER PASSWORD WILL BE UPPERCASE",
    # ---- 救援码 / 密码提示 ----
    "请输入主密码": "Enter your master password",
    "RECOVERY · 输入救援码": "RECOVERY · ENTER CODE",
    "24 位字母数字 · 横线可省略 · 救援码不解锁时长限制":
        "24 letters/digits · dashes optional",
    "忘记主密码？用救援码解锁": "Forgot it? Unlock with recovery code",
    "← 返回主密码解锁": "← Back to master password",
    "粘贴或输入救援码": "Paste or type recovery code",
    "救援码与提示": "Recovery & hint",
    "主密码忘了的退路": "A way back if you forget it",
    "还没设救援码 · 忘了就打不开": "No recovery code yet · no way back",
    "已设救援码": "Code is set",
    "去设置": "Set up",
    "找回与提示": "Recovery & hint",
    "主密码忘了的两条退路 · 都在本机，不联网":
        "Two ways back · both stay on this PC",
    "关闭": "Close",
    "密码提示": "Password hint",
    "保存提示": "Save hint",
    "解锁前就要显示，所以它是明文保存的 · 别写密码本身":
        "Shown before unlock, so it is stored in plain text · never the password",
    "救援码": "Recovery code",
    "忘了主密码时用它把库打开；主密码不变":
        "Opens the vault if the master password is lost · password unchanged",
    "生成救援码": "Create code",
    "复制救援码": "Copy code",
    "关闭救援码": "Turn off",
    "已设置 · 锁屏上会出现「忘记主密码？」的入口":
        "Set · the lock screen now offers a recovery entry",
    "只显示这一次 · 请立刻抄写，库里另存了一份可再复制":
        "Shown once · write it down; a copy stays inside the vault",
    "没设救援码：主密码一忘，库就打不开了（我们也看不到你的密码）":
        "No recovery code: forgetting the master password means a locked vault",
    "已设置 · 想看完整码请点「复制」": "Set · tap Copy to see the full code",
    "· 救援码 24 位，除横线外不区分大小写，抄的时候可以只写字母数字。":
        "· 24 characters, case-insensitive, dashes optional.",
    "· 生成或更换救援码不改主密码；改主密码会自动用同一个救援码重包。":
        "· Creating a code never changes the password; changing the password re-wraps the same code.",
    "· 救援码等同备用钥匙：拿到它的人能开库，请单独保管、别和库放一起。":
        "· It is a spare key: keep it apart from the vault file.",
    "提示已保存到锁屏": "Hint saved to the lock screen",
    "新救援码已生成 · 抄下来存到手机或纸上":
        "New code created · copy it to paper or your phone",
    "救援码已复制 · 15 分钟后剪贴板自动清空":
        "Code copied · clipboard clears in 15 minutes",
    "救援码已关闭": "Recovery code turned off",
    "读不到救援码，可先「换一个」": "Cannot read the code, try creating one",
    "这个库没设救援码": "This vault has no recovery code",
    # ---- 救援码发邮箱 / 提示校验 ----
    "明文保存（解锁前要显示）· 和主密码相同会被拒绝，提示本身不进库":
        "Plain text (shown before unlock) · rejected if it equals the password",
    "发到邮箱": "Email it",
    "你的邮箱，例：me@example.com": "your@email.com",
    "打开系统邮件客户端，正文已带码，由你自己点发送 · 程序不联网":
        "Opens your mail app with the code in the body · this app never goes online",
    "存成文件": "Save as file",
    "没装邮件客户端就存文件，再拷到 U 盘或另一台机器":
        "No mail app? Save a file and copy it to a USB drive",
    "提示不能和主密码一样（也不能只差空格）· 请换一句":
        "The hint cannot be the master password · use something else",
    "提示太短，至少两个字，等于给贼递线索":
        "Too short · at least 2 characters",
    "新救援码已生成 · 发邮箱或抄下来": "New code created · email it or write it down",
    "已交给邮件客户端 · 请在那边点发送（程序自己不联网）":
        "Handed to your mail app · press Send there",
    "没有可用的邮件客户端，改用「存成文件」": "No mail app found · use Save as file",
    "还没有救援码，先点「生成救援码」": "No code yet · create one first",
    "只显示这一次 · 请立刻发邮箱或抄写，库里另存一份可再复制":
        "Shown once · email it now; a copy stays inside the vault",
    "已保存 · 建议再拷到 U 盘或另一台设备": "Saved · copy it to a USB drive as well",
    "保存救援码": "Save recovery code",
    "救援码不对": "Wrong recovery code",
    "还没有库": "No vault yet",
})


# 句内片段替换：界面里很多句子是把「站点名 + · + 数字 + 量词」拼出来的，
# 整句匹配不上，就在这里把量词和碎片先换掉（只换碎片，不动站点名等数据）。
SUBS = [
    # ---- 多库：库身份（拼接出来的，逐条规则翻译）----
    (re.compile(r"^『(.+)』的保险柜$"), r"\1's vault"),
    (re.compile(r"^(\d+) 个库 · 密码决定进哪个$"),
     r"\1 vaults · your password picks one"),
    (re.compile(r"^＋ 新建一个保险柜（给家里另一个人用）$"),
     r"+ New vault (for someone else in the house)"),
    (re.compile(r"^最多 (\d+) 个字 · 名字随库加密，换台机器跟着走$"),
     r"Up to \1 chars · name is encrypted with the vault and travels with it"),
    (re.compile(r"^绿光$"), r"Green"),
    (re.compile(r"^蓝光$"), r"Blue"),
    (re.compile(r"^黄光$"), r"Yellow"),
    (re.compile(r"看了 (\d+) 条，(\d+) 条值得动一下；都在本机算，不上传"),
     r"Checked \1 entries · \2 to fix · all local, nothing uploaded"),
    # ---- 整句带数字的，必须先于下面的碎片规则处理 ----
    (re.compile(r"删掉的先存这儿，能恢复，超\s*(\d+)\s*天自动清"),
     r"Deleted items wait here · auto-purged after \1 days"),
    (re.compile(r"弱密码、重复、到期、一年没改：(\d+)\s*条待处理"),
     r"Weak / reused / expiring / stale: \1 to fix"),
    (re.compile(r"按次、按天、按周一共\s*(\d+)\s*份，能挑一份恢复"),
     r"\1 backups so far · restore any one"),
    (re.compile(r"按次、按天、按周一共\s*(\d+)\s*份"), r"\1 backups so far"),
    (re.compile(r"占 (\d+) · 首次会弹一次防火墙，点「允许」"),
     r"Uses \1 · Windows Firewall asks once, click Allow"),
    (re.compile(r"配对码"), r"Pair code"),
    (re.compile(r"^提示："), r"Hint: "),
    (re.compile(r"主密码忘了的退路"), r"A way back if you forget it"),
    (re.compile(r"还没设救援码 · 忘了就打不开"), r"No recovery code · no way back"),
    (re.compile(r"站点 / 名称"), r"Site / name"),
    (re.compile(r"必填"), r"required"),
    (re.compile(r"(\d+) 个身份"), r"\1 identities"),
    (re.compile(r"删掉的先放这儿，一共 (\d+) 条；恢复就回列表"),
     r"Deleted items land here · \1 in total · restore puts them back"),
    (re.compile(r"一共 (\d+) 份 · 最近 "), r"\1 backups · newest "),
    (re.compile(r"滚动 (\d+) 份"), r"Rolling \1"),
    (re.compile(r"每天 (\d+) 份"), r"Daily \1"),
    (re.compile(r"每周 (\d+) 份"), r"Weekly \1"),
    (re.compile(r"↓ 还有 (\d+) 份，滚轮往下翻"), r"↓ \1 more · scroll down"),
    (re.compile(r"(\d+)\s*个站点"), r"\1 sites"),
    (re.compile(r"(\d+)\s*天前"), r"\1 d ago"),
    (re.compile(r"(\d+)\s*小时前"), r"\1 h ago"),
    (re.compile(r"(\d+)\s*分钟前"), r"\1 min ago"),
    (re.compile(r"(\d+)\s*个月前"), r"\1 mo ago"),
    (re.compile(r"(\d+)\s*秒后隐藏"), r"hides in \1 s"),
    (re.compile(r"(\d+)\s*位\s*·\s*点一下显形"), r"\1 chars · reveal"),
    (re.compile(r"(\d+)\s*位"), r"\1 chars"),
    (re.compile(r"·\s*点一下显形"), r"· reveal"),
    (re.compile(r"(\d+)\s*条"), r"\1 entries"),
    (re.compile(r"(\d+)\s*个"), r"\1 items"),
    (re.compile(r"(\d+)\s*项"), r"\1 items"),
    (re.compile(r"(\d+)\s*份"), r"\1 backups"),
    (re.compile(r"(\d+)\s*次"), r"\1 times"),
    (re.compile(r"(\d+)\s*天后"), r"\1 days later"),
    (re.compile(r"(\d+)\s*天"), r"\1 days"),
    (re.compile(r"(\d+)\s*分钟后清空"), r"clears in \1 min"),
    (re.compile(r"(\d+)\s*秒后清空"), r"clears in \1 s"),
    # 列表/详情里的小标题
    (re.compile(r"本机"), r"local"),
    (re.compile(r"上次用过"), r"Last used"),
    (re.compile(r"已解锁"), r"UNLOCKED"),
    (re.compile(r"已锁定"), r"LOCKED"),
    (re.compile(r"·\s*应用"), r"· app"),
    (re.compile(r"·\s*网页"), r"· web"),
    (re.compile(r"·\s*卡片"), r"· card"),
    (re.compile(r"·\s*密钥"), r"· secret"),
]

# 收尾修单数：英文里 1 不带 s
SINGLE = [
    (re.compile(r"\b1 identities\b"), "1 identity"),
    (re.compile(r"\b1 sites\b"), "1 site"),
    (re.compile(r"\b1 entries\b"), "1 entry"),
    (re.compile(r"\b1 items\b"), "1 item"),
    (re.compile(r"\b1 backups\b"), "1 backup"),
    (re.compile(r"\b1 times\b"), "1 time"),
    (re.compile(r"\b1 chars\b"), "1 char"),
    (re.compile(r"\b1 days\b"), "1 day"),
]


RULES = [
    # ---- 列表屏：拼接出来的句子（先具体，后笼统）----
    (re.compile(r"本机 · (\d+) 个身份"), r"local · \1 identities"),
    (re.compile(r"(.+?) · (\d+) 个身份"), r"\1 · \2 identities"),
    (re.compile(r"(\d+) 个身份"), r"\1 identities"),
    (re.compile(r"(\d+) 位 · 点一下显形"), r"\1 chars · click to reveal"),
    (re.compile(r"上次用过 (.+)"), r"Last used \1"),
    (re.compile(r"(\d+) 分钟前"), r"\1 min ago"),
    (re.compile(r"(\d+) 小时前"), r"\1 h ago"),
    (re.compile(r"(\d+) 天前"), r"\1 d ago"),
    (re.compile(r"(\d+) 个月前"), r"\1 mo ago"),
    (re.compile(r"没有匹配「(.+)」的条目"), r"No entries matching “\1”"),
    (re.compile(r"已在浏览器打开 (.+)"), r"Opened in browser: \1"),
    (re.compile(r"只看收藏（(\d+) 条）· 再按 Ctrl\+Shift\+D 看全部"),
     r"Favourites (\1) · Ctrl+Shift+D shows all"),
    (re.compile(r"改过 (\d+) 次"), r"changed \1 times"),
    (re.compile(r"(\d+) 秒后隐藏"), r"hides in \1 s"),
    (re.compile(r"账号 (.+)"), r"Account \1"),

    # ---- 设置页 ----
    (re.compile(r"删掉的先存这儿，共 (\d+) 条"),
     r"Deleted items wait here — \1 in total"),
    (re.compile(r"，超 (\d+) 天自动清"), r", auto-purged after \1 days"),
    (re.compile(r"弱密码、重复、到期、一年没改：(\d+) 条待处理"),
     r"Weak / reused / expiring / stale: \1 to fix"),
    (re.compile(r"看看 (\d+)"), r"Review \1"),
    (re.compile(r"按次、按天、按周一共 (\d+) 份，能挑一份恢复"),
     r"\1 backups so far — restore any one of them"),
    (re.compile(r"(\d+) 份"), r"\1 backups"),

    # ---- 通用数量 ----
    (re.compile(r"共 (\d+) 条"), r"\1 entries"),
    (re.compile(r"(\d+) 条"), r"\1 entries"),
    (re.compile(r"(\d+) 个"), r"\1 items"),
    (re.compile(r"(\d+) 项"), r"\1 items"),
    (re.compile(r"(\d+) 天"), r"\1 days"),
    (re.compile(r"(\d+) 分钟后清空"), r"clears in \1 min"),
    (re.compile(r"(\d+) 秒后清空"), r"clears in \1 s"),
]

# ---------------- 2026-12-22 改版：快捷解锁 / 银行卡 / 标签 / 离线弱口令 ----------------
EN.update({
    # 快捷解锁（设置面板 + 面板行）
    "快捷解锁": "Quick unlock",
    "人脸 / 指纹 / NFC 卡 / 手机验证器快速开门":
        "Face / fingerprint / NFC card / phone authenticator",
    "只解开本机包裹，主密码永远可用":
        "Unwraps this machine's key only · master password always works",
    "Windows Hello 人脸/指纹": "Windows Hello face / fingerprint",
    "NFC 卡（PC/SC）": "NFC card (PC/SC)",
    "手机验证器（TOTP）": "Phone authenticator (TOTP)",
    "语音二次确认": "Voice confirmation",
    "开启": "Turn on",
    "吊销": "Revoke",
    "不可用": "Unavailable",
    "未开启 · 点开启时当场检测": "Off · checked when you turn it on",
    "已开启": "On",
    "已锁定 · 失败次数过多": "Locked · too many failures",
    "未知原因": "unknown reason",

    # 锁屏：手机验证码态与通道标签
    "手机": "Phone",
    "语音": "Voice",
    "PHONE · 输入手机验证码": "PHONE · enter your 6-digit code",
    "输入手机上的 6 位验证码": "6-digit code from your phone",
    "手机验证器 6 位码 · 30 秒换一次 · 错 3 次锁该通道":
        "6-digit phone code · rotates every 30 s · 3 misses lock it",

    # 快捷解锁的提示与错误（门板铭牌上很短的句子）
    "未通过人脸/指纹确认": "Face / fingerprint not confirmed",
    "卡片不匹配或未插卡": "Card mismatch or no card",
    "手机验证码不对": "Wrong phone code",
    "语音口令未识别通过": "Voice phrase not recognised",
    "该通道未开启": "This channel is off",
    "主密码已变更，请重新绑定快捷解锁":
        "Master password changed · re-bind quick unlock",
    "失败次数过多，该通道已锁定，请用主密码解锁后重新绑定":
        "Too many failures · channel locked, use the master password to re-bind",
    "包裹不属于当前库": "Wrapped key belongs to another vault",
    "包裹已损坏，拒绝解锁": "Wrapped key is broken",
    "没读到卡": "No card read",
    "库文件读不出来": "Vault file unreadable",
    "快捷解锁不可用": "Quick unlock unavailable",
    "取因子失败": "Factor check failed",
    "先解锁再设置快捷解锁": "Unlock first, then set up quick unlock",
    "开启快捷解锁前请先核对主密码": "Confirm the master password first",
    "已吊销，这个方式再也解不开本机这份库":
        "Revoked · this method can no longer open this vault",

    # 记录类型：银行卡 / 安全笔记
    "账号密码": "Login",
    "安全笔记": "Secure note",
    "银行卡": "Bank card",
    "银行": "Bank",
    "卡号": "Card number",
    "持卡人": "Cardholder",
    "有效期": "Expiry",
    "安全码": "CVV",
    "例：招商银行": "e.g. China Merchants Bank",
    "12~19 位，只存本机加密库": "12–19 digits · local encrypted vault only",
    "卡片上的姓名": "Name printed on the card",
    "MM/YY，例：09/28": "MM/YY, e.g. 09/28",
    "卡背 3 位，始终掩码显示": "3 digits on the back · always masked",
    "看卡号前请核对主密码": "Confirm the master password to see the number",
    "银行卡卡号请点「看全部」核对": "Tap Show all to verify the card number",

    # 标签
    "标签": "Tags",
    "逗号分隔，例：工作, 常用": "Comma separated, e.g. work, personal",
    "显示全部条目": "Show all entries",

    # 离线弱口令比对
    "离线弱口令比对": "Offline weak-password check",
    "本地比对 · 不联网 · 规则生成语料，覆盖有限":
        "Local only · offline · rule-generated wordlist, limited coverage",
    "常见英文口令": "common English password",
    "拼音弱口令": "pinyin password",
    "键盘走位": "keyboard walk",
    "站点品牌词": "site or brand word",
})

RULES[0:0] = [
    # ---- 快捷解锁 ----
    (re.compile(r"已开启 · 绑定码已复制（(\d+) 秒后清空），导入手机验证器"),
     r"On · setup code copied (clears in \1 s) — import it to your authenticator"),
    (re.compile(r"已锁定 · 失败次数过多 · 绑定 (.+)"),
     r"Locked · too many failures · bound \1"),
    (re.compile(r"已开启 · 绑定 (.+)"), r"On · bound \1"),
    (re.compile(r"不可用：(.+)"), r"Unavailable: \1"),
    (re.compile(r"没开启：(.+)"), r"Not turned on: \1"),

    # ---- 银行卡 / 标签 ----
    (re.compile(r"完整卡号已复制（(\d+) 秒后清剪贴板）"),
     r"Card number copied (clipboard clears in \1 s)"),
    (re.compile(r"标签「(.+)」筛选（(\d+) (?:条|entries)）· 再点一次取消"),
     r"Tag \u201c\1\u201d (\2) · tap again to clear"),

    # ---- 离线弱口令：标题 · 类别 ----
    (re.compile(r"(.+) · 常见英文口令"), r"\1 · common English password"),
    (re.compile(r"(.+) · 拼音弱口令"), r"\1 · pinyin password"),
    (re.compile(r"(.+) · 键盘走位"), r"\1 · keyboard walk"),
    (re.compile(r"(.+) · 站点品牌词"), r"\1 · site or brand word"),
    (re.compile(r"命中 (\d+) 条"), r"\1 hits"),
]
# 快捷解锁：探测原因（会拼进「不可用：…」里显示）
EN.update({
    "本机没有指纹/人脸设备": "no fingerprint / face device on this PC",
    "Windows Hello 尚未在系统里设置": "Windows Hello is not set up",
    "未检测到登录用户": "no signed-in user detected",
    "Hello 探测超时，暂不可用": "Hello probe timed out",
    "WinRT 不可用，Hello 通道不可用": "WinRT unavailable · Hello channel is off",
    "未检测到 PC/SC 读卡器": "no PC/SC reader found",
    "PC/SC 上下文建立失败": "PC/SC context failed",
    "枚举读卡器失败": "could not list readers",
    "系统语音识别可用（需麦克风）": "system speech available (needs a mic)",
    "System.Speech 不可用，语音通道不可用":
        "System.Speech unavailable · voice channel is off",
    "语音识别探测超时": "speech probe timed out",
    "手机验证器离线配对（TOTP），不联网": "offline TOTP pairing · no network",
    "标准的 TOTP 验证器（微软/谷歌验证器都行）": "any TOTP authenticator works",
})

# 巧手改版：整句词条（先于片段替换命中，免得「本机」「条」被拆开翻）
EN.update({
    "不可用：本机没有指纹/人脸设备": "Unavailable: no fingerprint / face device on this PC",
    "不可用：Windows Hello 尚未在系统里设置": "Unavailable: Windows Hello is not set up",
    "不可用：未检测到登录用户": "Unavailable: no signed-in user detected",
    "不可用：未检测到 PC/SC 读卡器": "Unavailable: no PC/SC reader found",
    "不可用：System.Speech 不可用，语音通道不可用":
        "Unavailable: System.Speech is missing, voice channel is off",
    "不可用：WinRT 不可用，Hello 通道不可用":
        "Unavailable: WinRT is missing, Hello channel is off",
    "不可用：Hello 探测超时，暂不可用": "Unavailable: Hello probe timed out",
    "不可用：语音识别探测超时": "Unavailable: speech probe timed out",
    "快捷解锁开着 · 手机验证器离线配对（TOTP），不联网":
        "On · offline TOTP pairing, no network",
})

# 标签筛选的提示先被片段规则翻译成「N entries」，这里按译后形态再收一次
RULES[0:0] = [
    (re.compile(r"标签「(.+)」筛选（(\d+) entries）· 再点一次取消"),
     "Tag \u201c\\1\u201d (\\2) · tap again to clear"),
]

RULES[0:0] = [
    (re.compile(r"已开启 · 绑定码已复制（clears in (\d+) s），导入手机验证器"),
     r"On · setup code copied (clears in \1 s) — import it to your authenticator"),
]

# ---------------------------------------------------------------- 分模块词条
# 证件 / 照片 / 识别 / 文件加密 / 设置页各自有一份词条，追加到这里，
# 免得一个文件里几千行互相打架。模块缺失就跳过（打包或裁剪时也安全）。
for _extra in ("lang_en_docui", "lang_en_photos", "lang_en_ocr",
               "lang_en_doclist", "lang_en_filecrypt", "lang_en_settings",
               "lang_en_files"):
    try:
        _mod = __import__(_extra)
        EN.update(dict(getattr(_mod, "EN", {}) or {}))
        RULES.extend(list(getattr(_mod, "RULES", []) or []))
        SUBS.extend(list(getattr(_mod, "SUBS", []) or []))
    except Exception:
        continue

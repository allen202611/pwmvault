# -*- coding: utf-8 -*-
"""名称 → 网址 本地建议库。

纯本地，不联网：一张常用站点别名表 + 你自己库里已存过的站点（后者优先，
因为那是你的真实用法）。编辑页输入名称时用它把网址补上；补不上就提示你自己填。
"""
from __future__ import annotations

import re
import unicodedata

# 名称/别名 → 网址（登录页优先，没有就站点根）
KNOWN: dict[str, str] = {
    # —— 国内常用 ——
    "淘宝": "https://login.taobao.com",
    "天猫": "https://login.tmall.com",
    "支付宝": "https://www.alipay.com",
    "阿里云": "https://signin.aliyun.com",
    "1688": "https://login.1688.com",
    "闲鱼": "https://www.goofish.com",
    "京东": "https://passport.jd.com/new/login.aspx",
    "拼多多": "https://mobile.yangkeduo.com/login.html",
    "苏宁": "https://passport.suning.com",
    "唯品会": "https://passport.vip.com",
    "小红书": "https://www.xiaohongshu.com",
    "抖音": "https://www.douyin.com",
    "抖店": "https://fxg.jinritemai.com",
    "快手": "https://www.kuaishou.com",
    "微博": "https://weibo.com/login.php",
    "微信": "https://wx.qq.com",
    "微信公众号": "https://mp.weixin.qq.com",
    "企业微信": "https://work.weixin.qq.com",
    "qq": "https://im.qq.com",
    "qq号": "https://im.qq.com",
    "qq邮箱": "https://mail.qq.com",
    "qq邮件": "https://mail.qq.com",
    "邮箱": "https://mail.qq.com",
    "网易邮箱": "https://mail.163.com",
    "163": "https://mail.163.com",
    "126": "https://mail.126.com",
    "outlook": "https://outlook.live.com",
    "gmail": "https://mail.google.com",
    "百度": "https://passport.baidu.com",
    "百度网盘": "https://pan.baidu.com",
    "夸克": "https://pan.quark.cn",
    "阿里云盘": "https://www.alipan.com",
    "迅雷": "https://i.xunlei.com",
    "知乎": "https://www.zhihu.com/signin",
    "豆瓣": "https://accounts.douban.com/passport/login",
    "b站": "https://passport.bilibili.com/login",
    "哔哩哔哩": "https://passport.bilibili.com/login",
    "bilibili": "https://passport.bilibili.com/login",
    "腾讯视频": "https://v.qq.com",
    "爱奇艺": "https://passport.iqiyi.com",
    "优酷": "https://account.youku.com",
    "芒果tv": "https://passport.mgtv.com",
    "网易云音乐": "https://music.163.com",
    "qq音乐": "https://y.qq.com",
    "酷狗": "https://www.kugou.com",
    "喜马拉雅": "https://www.ximalaya.com",
    "起点": "https://passport.yuewen.com",
    "番茄小说": "https://fanqienovel.com",
    "高德": "https://www.amap.com",
    "百度地图": "https://map.baidu.com",
    "携程": "https://passport.ctrip.com",
    "飞猪": "https://www.fliggy.com",
    "去哪儿": "https://user.qunar.com",
    "同程": "https://www.ly.com",
    "12306": "https://kyfw.12306.cn",
    "滴滴": "https://www.didiglobal.com",
    "美团": "https://passport.meituan.com",
    "大众点评": "https://account.dianping.com",
    "饿了么": "https://h5.ele.me/login",
    "肯德基": "https://www.kfc.com.cn",
    "麦当劳": "https://www.mcdonalds.com.cn",
    "瑞幸": "https://www.luckincoffee.com",
    "星巴克": "https://www.starbucks.com.cn",
    "顺丰": "https://www.sf-express.com",
    "中国邮政": "https://www.ems.com.cn",
    "国家电网": "https://www.95598.cn",
    "中国移动": "https://www.10086.cn",
    "中国联通": "https://www.10010.com",
    "中国电信": "https://www.189.cn",
    # —— 金融 ——
    "工商银行": "https://mybank.icbc.com.cn",
    "建设银行": "https://ebank.ccb.com",
    "农业银行": "https://www.abchina.com",
    "中国银行": "https://ebsnew.boc.cn",
    "交通银行": "https://pbank.95559.com.cn",
    "招商银行": "https://pbsz.ebank.cmbchina.com",
    "邮储银行": "https://pbank.psbc.com",
    "民生银行": "https://ebank.cmbc.com.cn",
    "浦发银行": "https://ebank.spdb.com.cn",
    "中信银行": "https://ebank.citicbank.com",
    "兴业银行": "https://ebank.cib.com.cn",
    "平安银行": "https://ebank.pingan.com",
    "光大银行": "https://ebank.cebbank.com",
    "华夏银行": "https://ebank.hxb.com.cn",
    "广发银行": "https://ebank.cgbchina.com.cn",
    "支付宝账单": "https://consumeprod.alipay.com",
    "微信支付": "https://pay.weixin.qq.com",
    "云闪付": "https://wallet.95516.com",
    "同花顺": "https://upass.10jqka.com.cn",
    "东方财富": "https://passport.eastmoney.com",
    "雪球": "https://xueqiu.com",
    "天天基金": "https://passport.1234567.com.cn",
    "支付宝基金": "https://www.alipay.com",
    "中国平安": "https://www.pingan.com",
    "中国人寿": "https://www.e-chinalife.com",
    "众安": "https://www.zhongan.com",
    # —— 工作 / 开发 ——
    "钉钉": "https://login.dingtalk.com",
    "飞书": "https://www.feishu.cn",
    "lark": "https://www.larksuite.com",
    "腾讯会议": "https://meeting.tencent.com",
    "腾讯文档": "https://docs.qq.com",
    "石墨": "https://shimo.im",
    "语雀": "https://www.yuque.com",
    "notion": "https://www.notion.so/login",
    "wps": "https://account.wps.cn",
    "金山文档": "https://www.kdocs.cn",
    "百度文库": "https://wenku.baidu.com",
    "csdn": "https://passport.csdn.net",
    "掘金": "https://juejin.cn",
    "博客园": "https://account.cnblogs.com",
    "github": "https://github.com/login",
    "gitee": "https://gitee.com/login",
    "gitlab": "https://gitlab.com/users/sign_in",
    "cnb": "https://cnb.cool",
    "stackoverflow": "https://stackoverflow.com/users/login",
    "npm": "https://www.npmjs.com/login",
    "docker": "https://hub.docker.com",
    "cloudflare": "https://dash.cloudflare.com/login",
    "阿里云控制台": "https://signin.aliyun.com",
    "腾讯云": "https://cloud.tencent.com/login",
    "华为云": "https://auth.huaweicloud.com",
    "火山引擎": "https://console.volcengine.com",
    "七牛": "https://portal.qiniu.com",
    "又拍云": "https://console.upyun.com",
    "openai": "https://platform.openai.com/login",
    "chatgpt": "https://chat.openai.com",
    "claude": "https://claude.ai/login",
    "豆包": "https://www.doubao.com",
    "扣子": "https://www.coze.cn",
    "魔搭": "https://www.modelscope.cn",
    "huggingface": "https://huggingface.co/login",
    "kaggle": "https://www.kaggle.com/account/login",
    "微信开放平台": "https://open.weixin.qq.com",
    "qq互联": "https://connect.qq.com",
    "支付宝开放平台": "https://open.alipay.com",
    "百度开发者": "https://developer.baidu.com",
    "小米开放平台": "https://dev.mi.com",
    "华为开发者": "https://developer.huawei.com",
    "苹果开发者": "https://developer.apple.com/account",
    "app store connect": "https://appstoreconnect.apple.com",
    "微软合作伙伴": "https://partner.microsoft.com",
    "微软账号": "https://account.microsoft.com",
    "azure": "https://portal.azure.com",
    "aws": "https://console.aws.amazon.com",
    "steam": "https://store.steampowered.com/login",
    "tap tap": "https://www.taptap.cn",
    "taptap开发者": "https://developer.taptap.cn",
    "unity": "https://id.unity.com",
    "godot": "https://godotengine.org",
    "epic": "https://www.epicgames.com/account",
    "itch": "https://itch.io/login",
    # —— 社交 / 境外 ——
    "telegram": "https://web.telegram.org",
    "discord": "https://discord.com/login",
    "x": "https://x.com/login",
    "twitter": "https://x.com/login",
    "facebook": "https://www.facebook.com/login",
    "instagram": "https://www.instagram.com/accounts/login",
    "youtube": "https://accounts.google.com",
    "netflix": "https://www.netflix.com/login",
    "亚马逊": "https://www.amazon.com/ap/signin",
    "amazon": "https://www.amazon.com/ap/signin",
    "ebay": "https://signin.ebay.com",
    "paypal": "https://www.paypal.com/signin",
    "reddit": "https://www.reddit.com/login",
    "medium": "https://medium.com/m/signin",
    "linkedin": "https://www.linkedin.com/login",
    "维基百科": "https://zh.wikipedia.org",
    "谷歌": "https://accounts.google.com",
    "google": "https://accounts.google.com",
    "谷歌邮箱": "https://mail.google.com",
    # —— 创作 / 变现 / AI 工具（自己天天用的那批） ——
    "爱发电": "https://afdian.com",
    "afdian": "https://afdian.com",
    "面包多": "https://mianbaoduo.com",
    "patreon": "https://www.patreon.com/login",
    "github sponsors": "https://github.com/sponsors",
    "剪映": "https://www.capcut.cn",
    "抖音创作者": "https://creator.douyin.com",
    "抖音开放平台": "https://developer.open-douyin.com",
    "巨量引擎": "https://www.oceanengine.com",
    "微信读书": "https://weread.qq.com",
    "番茄作家": "https://fanqienovel.com/writer",
    "起点作家": "https://write.qq.com",
    "哔哩哔哩创作中心": "https://member.bilibili.com",
    "小红书创作": "https://creator.xiaohongshu.com",
    "知乎创作": "https://www.zhihu.com/creator",
    "百度百家号": "https://baijiahao.baidu.com",
    "头条号": "https://mp.toutiao.com",
    "视频号助手": "https://channels.weixin.qq.com",
    "openai 平台": "https://platform.openai.com/login",
    "deepseek": "https://platform.deepseek.com",
    "智谱": "https://open.bigmodel.cn",
    "月之暗面": "https://platform.moonshot.cn",
    "百炼": "https://bailian.console.aliyun.com",
    "ollama": "https://ollama.com",
    "siliconflow": "https://cloud.siliconflow.cn",
    "硅基流动": "https://cloud.siliconflow.cn",
    "cursor": "https://cursor.com",
    "vercel": "https://vercel.com/login",
    "netlify": "https://app.netlify.com",
    "cloudflare 面板": "https://dash.cloudflare.com/login",
    # —— 招聘 / 政务 / 教育（家里和孩子的事都要用） ——
    "boss直聘": "https://www.zhipin.com",
    "智联招聘": "https://passport.zhaopin.com",
    "前程无忧": "https://login.51job.com",
    "猎聘": "https://www.liepin.com",
    "学信网": "https://account.chsi.com.cn",
    "研招网": "https://yz.chsi.com.cn",
    "中国教育考试网": "https://ntce.neea.edu.cn",
    "交管12123": "https://gab.122.gov.cn",
    "个人所得税": "https://etax.chinatax.gov.cn",
    "电子税务局": "https://etax.chinatax.gov.cn",
    "国家医保": "https://fuwu.nhsa.gov.cn",
    "社保查询": "https://si.12333.gov.cn",
    "重庆政务服务": "https://zwfw.cq.gov.cn",
    "重庆市人力社保": "https://rlsbj.cq.gov.cn",
}

# 名称里常见的后缀，匹配前剥掉：「淘宝网」「京东商城」
_NOISE = ("网", "网站", "官网", "商城", "平台", "账号", "账户", "帐号", "登录", "登陆",
          "网页版", "app", "客户端", "企业版", "个人版", "会员")


def _norm(text: str) -> str:
    s = unicodedata.normalize("NFKC", str(text or "")).strip().lower()
    # 「QQ邮箱（工作）」这种括注先整段拿掉：括注里多是备注，不是站点名
    s = re.sub(r"[（(\[【][^）)\]】]*[）)\]】]", "", s)
    s = re.sub(r"[\s\-_·、,，。.]+", "", s)
    for w in _NOISE:
        if len(s) > len(w) + 1 and s.endswith(w):
            s = s[: -len(w)]
    return s


def from_entries(entries: list[dict]) -> dict[str, str]:
    """从自己已有的条目里学：名称 → 网址（同一名称取最近更新的那条）。"""
    learned: dict[str, str] = {}
    for e in entries or []:
        url = str(e.get("url") or "").strip()
        title = str(e.get("title") or "").strip()
        if not url or not title or not url.lower().startswith(("http://", "https://")):
            continue
        key = _norm(title)
        if key and key not in learned:
            learned[key] = url
    return learned


def _longest_in(key: str, table: dict) -> str:
    """名称里包含的已知词里取最长的一条：避免「qq邮箱」被更短的「qq」抢先。"""
    best = ""
    for name in table:
        if len(name) >= 2 and name in key and len(name) > len(best):
            best = name
    return best


def suggest(title: str, entries: list[dict] | None = None) -> tuple[str, str]:
    """返回 (网址, 命中方式)。命中方式：learned / exact / prefix / fuzzy / ''。"""
    key = _norm(title)
    if len(key) < 1:
        return "", ""
    table = {_norm(k): v for k, v in KNOWN.items()}
    learned = from_entries(entries or [])
    # 邮箱类：自己库里可能存的是「qq.com」这种主页，先把内置的登录页优先给出来
    if ("邮箱" in key or "邮件" in key) and key in table:
        return table[key], "exact"
    if key in learned:
        return learned[key], "learned"
    # 名称里含自己存过的站点名（「淘宝-工作号」）；取最长的那条，别被短的抢先
    hit = _longest_in(key, learned)
    if hit:
        return learned[hit], "learned"
    if key in table:
        return table[key], "exact"
    hit = _longest_in(key, table)
    if hit:
        return table[hit], "prefix"
    # 宽松：前后缀包含 & 相似度
    import difflib

    best, best_ratio = "", 0.0
    for name, url in table.items():
        ratio = difflib.SequenceMatcher(None, key, name).ratio()
        if ratio > best_ratio:
            best, best_ratio = url, ratio
    if best and best_ratio >= 0.72:
        return best, "fuzzy"
    return "", ""


def has_hint(title: str, entries: list[dict] | None = None) -> bool:
    return bool(suggest(title, entries)[0])

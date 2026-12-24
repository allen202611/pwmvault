"""版本号只有这一处。界面角标、exe 文件属性、安装包版本都从这里取。"""

VERSION = "0.7.33"
STAGE = "s1"                 # 里程碑：s0 骨架 / s1 功能 / s2 备份 / s3 同步 / s4 产品化 / s5 回环桥 / s6 MSIX / s7 商店就绪 / s9 按钮四态与字号下限 / s1 首帧按钮态修复 / s1 列表标题与详情卡不再互相压 / s1 背面有效期按行放大重识别 / s1 详情改居中浮层
DISPLAY = f"v{VERSION}-{STAGE}"          # 界面上显示的样子
PRODUCT = "密码保险柜"
COMPANY = "PwmVault"
COPYRIGHT = "本地运行，数据只在自己电脑上"

# 内部版本号（Windows 资源用四段数字）
VERSION_TUPLE = (0, 7, 33, 0)



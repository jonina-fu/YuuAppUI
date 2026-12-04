"""设备基础设施：u2连接、层级解析、安全dump、熄屏/锁屏恢复。

所有页面与业务脚本共用唯一的设备连接（来自 android_bridge_server，
该模块在导入时完成 ADB 设备检查与 u2.connect）。
"""
import re
import time

import uiautomator2 as u2

from android_bridge_server import d  # noqa: F401  全局唯一设备连接

YUU_PKG = "com.dfg.anfield.sit"
PKG = YUU_PKG + ":id/"
NODE_RE = re.compile(r"<node[^>]*>")


def parse_nodes(xml):
    """把uiautomator层级xml解析为节点字典列表。

    字段：text/resource-id/desc/checked/bounds/cx/cy/top/bot
    """
    out = []
    for m in NODE_RE.finditer(xml):
        node = m.group(0)

        def attr(name, s=node):
            mm = re.search(rf'{name}="([^"]*)"', s)
            return mm.group(1) if mm else ""

        bm = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node)
        if not bm:
            continue
        l, t, r, b = map(int, bm.groups())
        out.append({
            "text": attr("text"), "rid": attr("resource-id"), "desc": attr("content-desc"),
            "checked": 'checked="true"' in node,
            "bounds": (l, t, r, b), "cx": (l + r) // 2, "cy": (t + b) // 2,
            "top": t, "bot": b,
        })
    return out


def wake_device():
    """熄屏/锁屏/通知栏遮挡时：点亮、收起状态栏、解锁（有PIN锁需人工解锁一次）"""
    print("设备熄屏/锁屏，尝试唤醒…")
    d.shell("input keyevent 224")       # WAKEUP
    time.sleep(1.2)
    d.shell("cmd statusbar collapse")   # 收起通知栏
    time.sleep(1)
    d.shell("wm dismiss-keyguard")
    time.sleep(1.2)
    d.swipe_ext("up", scale=0.8)        # 无密码锁时上滑解锁
    time.sleep(1)


def safe_dump(retries=4):
    """读取层级并重试：uiautomator偶发返回残缺层级（只有状态栏/systemui），
    检测到熄屏锁屏先唤醒再重读；返回最后一次dump，调用方需用应用包名判断有效性"""
    xml = ""
    for _ in range(retries):
        xml = d.dump_hierarchy()
        if xml and "anfield" in xml:
            return xml
        if xml and "systemui" in xml:
            wake_device()
            continue
        time.sleep(1)
    return xml or ""


def bring_app_foreground():
    """应用被退到桌面时重新拉起"""
    for _ in range(3):
        xml = safe_dump()
        if "anfield" in xml:
            return True
        print("yuu应用不在前台，重新拉起")
        d.app_start("com.dfg.anfield.sit")
        time.sleep(3.5)
    return False

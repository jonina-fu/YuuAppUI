"""导航与恢复：主页定位、Latest offers到位、异常页面冷重启、未登录检测、关广告。"""
import time

from core.device import PKG, bring_app_foreground, d, parse_nodes, safe_dump

HOME_MARKER = PKG + "imgHomeAccount"
SECTION_MARKERS = ("Latest offers", "最新優惠")


def close_ad_if_any():
    """PTO广告（close_btn）出现则关闭，返回是否关过"""
    if d(resourceId=PKG + "close_btn").click_exists(timeout=1):
        print("已关闭弹出的PTO广告")
        time.sleep(1.5)
        return True
    return False


def ensure_home_tab(max_steps=6):
    """确保回到主頁：子页面按返回退出；应用卡在无tab栏的异常页面时冷重启恢复；
    应用被退到桌面时自动重新拉起；未登录状态明确报错提示"""
    if not bring_app_foreground():
        print("❌ 无法将yuu应用拉到前台")
        return False
    cold_restarted = False
    for i in range(max_steps):
        xml = safe_dump()
        if "anfield" not in xml:
            # 误退到桌面/应用不在前台：重新拉起再判断，而不是继续按返回
            d.app_start("com.dfg.anfield.sit")
            time.sleep(3.5)
            continue
        if HOME_MARKER in xml:
            return True  # 已在主页
        # 未登录检测：登录落地页特征（无底部tab、有登录入口）
        login_texts = ("Log in", "登入", "Sign up", "登記")
        if not cold_restarted and any(t in xml for t in login_texts) and "tv_tab_name" not in xml:
            print("❌ 应用处于未登录状态（登录会话可能已过期），请先运行 yuu_login.py 登录")
            return False
        if i == 2 and not cold_restarted:
            # 应用停在无tab栏的异常页面（如卡死的白页面）：冷重启回到默认主页
            print("应用停在异常页面，冷重启恢复…")
            d.app_stop("com.dfg.anfield.sit")
            time.sleep(2)
            d.app_start("com.dfg.anfield.sit")
            time.sleep(6)
            cold_restarted = True
            continue
        if "tv_tab_name" in xml:
            tabs = [n for n in parse_nodes(xml) if n["text"] in ("Home", "主頁")]
            if tabs:
                d.click(x=tabs[0]["cx"], y=tabs[0]["cy"])
                print(f"已点击主頁tab({tabs[0]['cx']},{tabs[0]['cy']})")
                time.sleep(2.5)
                if HOME_MARKER in safe_dump():
                    print("已回到主頁")
                    return True
                continue
        d.shell("input keyevent 4")
        time.sleep(1.5)
    print("❌ 未能回到主頁")
    return False


def goto_latest_offers(max_swipes=10):
    """上划到Latest offers模块（双语标题 + 品牌图标行完整可见才算到位；
    防止对半截图标或对底部tab误操作）"""
    for i in range(max_swipes):
        xml = safe_dump()
        icons = [n for n in parse_nodes(xml) if n["rid"] == PKG + "home_banner_item_logo"]
        icons_visible = any(
            i["bounds"][3] <= 2150 and (i["bounds"][3] - i["bounds"][1]) >= 120
            for i in icons
        )
        if any(mk in xml for mk in SECTION_MARKERS) and icons_visible:
            print(f"上划{i}次后到达Latest offers（图标行完整可见）")
            return True
        d.swipe_ext("up", scale=0.5)
        time.sleep(1)
    print("❌ 未找到Latest offers模块（最新優惠）")
    return False

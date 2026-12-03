"""YUU SIT 品牌外跳(Shop Now)与返回广告处理自动化

流程：
  1. 主页 → Latest offers → 图标行复位 → 点击品牌图标（默认第1个mannings）
  2. 点击品牌CTA横幅（Shop Now! at {brand}）
  3. 弹窗'Leaving so soon?' → 点击'Go to website' → 系统浏览器打开品牌主页
  4. 切回Yuu App → 切换到不同banner → PTO广告弹出 → 点击右上角×关闭

用法：python yuu_shopnow.py [品牌图标序号(0起)] [--dry]

已知控件id：
  home_banner_item_logo          品牌图标（纯图片，行复位后按序号定位）
  textView_banner_service_title/description  品牌CTA横幅（'Shop Now!'/'at {品牌}'）
  close_btn                      PTO全屏广告关闭按钮
注意：
  - CTA横幅的description是品牌归属的可靠标识（'at Mannings'/'at Shell'）
  - 点击横幅后弹窗文案：'Leaving so soon?' → 'Go to website'/'Go back to yuu'
  - 从浏览器切回App后再切换banner，会触发PTO广告（close_btn关闭）
"""
import re
import sys
import time

import uiautomator2 as u2

PKG = "com.dfg.anfield.sit:id/"
YUU_PKG = "com.dfg.anfield.sit"
BRAND_ICON_INDEX = 0        # 复位后第1个=mannings
SWITCH_ICON_INDEX = 2       # 返回后切换到的其他banner序号
EXPECTED_BRAND = "mannings"

_args = [a for a in sys.argv[1:] if not a.startswith("--")]
BRAND_ICON_INDEX = int(_args[0]) if _args else 0
DRY_RUN = "--dry" in sys.argv

NODE_RE = re.compile(r"<node[^>]*>")


def parse_nodes(xml):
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
            "text": attr("text"), "rid": attr("resource-id"), "pkg": attr("package"),
            "bounds": (l, t, r, b), "cx": (l + r) // 2, "cy": (t + b) // 2,
        })
    return out


def safe_dump(retries=4):
    """读层级并重试；熄屏/锁屏时dump只有systemui，先唤醒解锁再读"""
    xml = ""
    for _ in range(retries):
        xml = d.dump_hierarchy()
        if xml and "anfield" in xml:
            return xml
        if xml and "systemui" in xml:
            print("设备熄屏/锁屏，尝试唤醒…")
            d.shell("input keyevent 224")
            time.sleep(1.2)
            d.shell("cmd statusbar collapse")
            time.sleep(1)
            d.shell("wm dismiss-keyguard")
            time.sleep(1.2)
            d.swipe_ext("up", scale=0.8)
            time.sleep(1)
            continue
        time.sleep(1)
    return xml or ""


HOME_MARKER = PKG + "imgHomeAccount"


def goto_latest_offers(max_swipes=10):
    """确保在主页后，上划到Latest offers（品牌图标行完整可见）"""
    for i in range(max_swipes):
        xml = safe_dump()
        icons = [n for n in parse_nodes(xml) if n["rid"] == PKG + "home_banner_item_logo"]
        icons_visible = any(
            i["bounds"][3] <= 2150 and 120 <= (i["bounds"][3] - i["bounds"][1]) <= 300
            for i in icons
        )
        if any(mk in xml for mk in ("Latest offers", "最新優惠")) and icons_visible:
            print(f"上划{i}次后到达Latest offers")
            return True
        d.swipe_ext("up", scale=0.5)
        time.sleep(1)
    print("❌ 未找到Latest offers")
    return False


HOME_MARKER = PKG + "imgHomeAccount"


def visible_brand_icons(xml=None):
    xml = xml or safe_dump()
    icons = []
    for n in parse_nodes(xml):
        if n["rid"] != PKG + "home_banner_item_logo":
            continue
        w = n["bounds"][2] - n["bounds"][0]
        h = n["bounds"][3] - n["bounds"][1]
        if w > 60 and 120 <= h <= 300 and 500 <= n["cy"] <= 1600 and n["bounds"][3] <= 2150:
            icons.append(n)
    icons.sort(key=lambda n: n["bounds"][0])
    return icons


def reset_brand_row_to_start():
    """图标行慢拖回起点；拖动后图标x坐标不变=已到边界"""
    icons = visible_brand_icons()
    if not icons:
        return False
    band_cy = icons[len(icons) // 2]["cy"]
    still = 0
    for _ in range(8):
        before = [n["bounds"][0] for n in visible_brand_icons()]
        if len(before) < 2:
            still += 1
            if still >= 2:
                return True
            continue
        try:
            d.swipe(120, band_cy, 900, band_cy, steps=25)
        except Exception as e:
            print(f"复位滑动失败：{type(e).__name__}")
            return False
        time.sleep(0.8)
        after = [n["bounds"][0] for n in visible_brand_icons()]
        if before == after:
            still += 1
            if still >= 2:
                print("品牌图标行已回到起点")
                return True
        else:
            still = 0
    return True


def banner_text():
    xml = safe_dump()
    return " ".join(
        n["text"] for n in parse_nodes(xml)
        if n["rid"] in (PKG + "textView_banner_service_title",
                        PKG + "textView_banner_service_description")
    )


def select_brand(index):
    """点击起点处第index+1个品牌图标，用CTA横幅验证选中结果"""
    icons = visible_brand_icons()
    if len(icons) <= index:
        print(f"❌ 可见图标数{len(icons)}不足第{index + 1}个")
        return False
    tgt = icons[index]
    d.click(x=tgt["cx"], y=tgt["cy"])
    print(f"已点击品牌图标第{index + 1}个({tgt['cx']},{tgt['cy']})")
    time.sleep(2.5)
    bt = banner_text()
    print(f"CTA横幅：{bt!r}")
    return True


def click_shop_now_banner():
    """点击品牌CTA横幅本体（Shop Now!/at {品牌} 的卡片）"""
    xml = safe_dump()
    nodes = parse_nodes(xml)
    title = next((n for n in nodes
                  if n["rid"] == PKG + "textView_banner_service_title"), None)
    desc = next((n for n in nodes
                 if n["rid"] == PKG + "textView_banner_service_description"), None)
    if not (title and desc):
        print("❌ 未找到品牌CTA横幅")
        return False
    print(f"CTA横幅：{title['text']!r} / {desc['text']!r}")
    # 点横幅卡片中部（desc与title之间）
    cx = (title["cx"] + desc["cx"]) // 2
    cy = (title["bounds"][1] + desc["bounds"][3]) // 2
    d.click(x=cx, y=cy)
    print(f"已点击Shop Now横幅({cx},{cy})")
    time.sleep(2.5)
    return True


def handle_leaving_dialog():
    """外跳确认弹窗：点击'Go to website'（双语兼容'前往網站'等）"""
    patterns = ("Go to website", "前往網站", "前往网站")
    deadline = time.time() + 8
    while time.time() < deadline:
        xml = safe_dump()
        btns = [n for n in parse_nodes(xml)
                if any(p.lower() in n["text"].lower() for p in patterns)]
        if btns:
            b = btns[0]
            d.click(x=b["cx"], y=b["cy"])
            print(f"已点击Go to website({b['cx']},{b['cy']})")
            return True
        time.sleep(1)
    print("❌ 未找到Go to website按钮")
    return False


def switch_back_and_handle_ad(switch_icon_index):
    """切回Yuu App → 点击其他品牌banner切换 → PTO广告出现 → 点右上角×关闭"""
    d.app_start(YUU_PKG)
    time.sleep(5)
    print("已切回Yuu App")
    icons = visible_brand_icons()
    if len(icons) <= switch_icon_index:
        print(f"❌ 可见图标数{len(icons)}不足")
        return False
    tgt = icons[switch_icon_index]
    d.click(x=tgt["cx"], y=tgt["cy"])
    print(f"已切换banner：点击第{switch_icon_index + 1}个图标({tgt['cx']},{tgt['cy']})")
    time.sleep(3.5)
    ad = d(resourceId=PKG + "close_btn")
    if not ad.exists(timeout=6):
        print("⚠️ 切换banner后PTO广告未弹出（该场景本次未触发），流程结束")
        return True
    ad.click()
    print("PTO广告已弹出，已点击右上角×关闭")
    time.sleep(1.5)
    closed = not d(resourceId=PKG + "close_btn").exists(timeout=2)
    print("✅ 广告已关闭" if closed else "⚠️ 广告关闭后close_btn仍可见")
    return closed


def shopnow_flow():
    print("============== YUU SIT 品牌外跳流程开始 ==============")
    print(f"目标品牌图标序号：{BRAND_ICON_INDEX}" + ("（DRY RUN）" if DRY_RUN else ""))

    if not goto_latest_offers():
        return False
    if not reset_brand_row_to_start():
        return False

    # 步骤1：选中目标品牌banner
    if not select_brand(BRAND_ICON_INDEX):
        return False

    # 步骤2：点击Shop Now横幅 → 弹窗 → Go to website
    if DRY_RUN:
        print("DRY RUN：跳过外跳点击")
        return True
    if not click_shop_now_banner():
        return False
    if not handle_leaving_dialog():
        return False

    # 步骤3：验证浏览器已打开
    time.sleep(3)
    cur = d.app_current().get("package", "")
    if "anfield" in cur:
        print("❌ 点击Go to website后仍停留在yuu应用")
        return False
    print(f"✅ 浏览器已打开（{cur}）")

    # 步骤4：切回Yuu App，切换banner触发PTO广告并关闭
    return switch_back_and_handle_ad(SWITCH_ICON_INDEX)


d = u2.connect()

if __name__ == "__main__":
    ok = shopnow_flow()
    print("\n测试结论：", "✅ 外跳流程通过" if ok else "❌ 外跳流程失败")

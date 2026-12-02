"""YUU SIT 7-Eleven 奖励兑换自动化

流程：首页 → 上划到Latest offers → Brand图标行右滑回起点 → 点击第5个图标(7-ELEVEN)
     → 筛选结果中按标题关键词找到目标卡片 → 点击卡片上的Redeem按钮
     → 弹层中再次点击Redeem确认 → 校验兑换结果（toast/积分余额变化）

用法：python yuu_redeem.py [卡片标题关键词]
默认目标：CHOCO FUDGE PREMIUM CAKE

已知控件id（2026-12实测）：
  home_banner_item_logo  Latest offers品牌图标行（纯图片，无文字/desc，按位置定位）
  titleTextView          offer卡片标题
  ctaTextView            offer卡片上的Redeem按钮
  itemRedeemBalanceTextView  兑换确认弹层底部的Redeem按钮
  close_btn              PTO全屏广告关闭按钮
注意：卡片上的Redeem按钮不会直接兑换，只会打开确认弹层，需要再点一次弹层里的Redeem。
"""
import re
import sys
import time

from android_bridge_server import d

CARD_TITLE_KEY = sys.argv[1] if len(sys.argv) > 1 else "CHOCO FUDGE PREMIUM CAKE"
BRAND_ICON_INDEX = int(sys.argv[2]) if len(sys.argv) > 2 else 4  # 复位后第5个=7-ELEVEN
PKG = "com.dfg.anfield.sit:id/"
# 界面可能被切成繁中/英文，关键标记全部双语
SECTION_MARKERS = ("Latest offers", "最新優惠")
REDEEM_PREFIXES = ("Redeem", "兌換")
TOAST_MARKERS = ("Reward redeemed", "已兌換", "兌換成功")
HOME_MARKER = PKG + "imgHomeAccount"  # 主页左上角profile图标（id不随语言变）

NODE_RE = re.compile(r"<node[^>]*>")


def safe_dump(retries=4):
    """读取层级并重试：uiautomator偶尔返回残缺层级（只有状态栏），
    以应用包名是否出现判断有效性，避免残缺dump导致误判误按"""
    xml = ""
    for _ in range(retries):
        xml = d.dump_hierarchy()
        if xml and "anfield" in xml:
            return xml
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


def parse_nodes(xml):
    """把uiautomator层级xml解析为节点字典列表（text/resource-id/desc/中心坐标）"""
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
            "bounds": (l, t, r, b), "cx": (l + r) // 2, "cy": (t + b) // 2,
        })
    return out


def close_ad_if_any():
    """PTO广告（close_btn）出现则关闭，返回是否关过"""
    if d(resourceId=PKG + "close_btn").click_exists(timeout=1):
        print("已关闭弹出的PTO广告")
        time.sleep(1.5)
        return True
    return False


def ensure_home_tab(max_steps=6):
    """确保回到主頁：被推入的子页面按返回键直到出现底部tab栏，再点主頁/Home；
    应用被退到桌面时自动重新拉起"""
    if not bring_app_foreground():
        print("❌ 无法将yuu应用拉到前台")
        return False
    for _ in range(max_steps):
        xml = safe_dump()
        if "anfield" not in xml:
            # 误退到桌面/应用不在前台：重新拉起再判断，而不是继续按返回
            d.app_start("com.dfg.anfield.sit")
            time.sleep(3.5)
            continue
        if HOME_MARKER in xml:
            return True  # 已在主页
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
        time.sleep(1.2)
    print("❌ 未能回到主頁")
    return False


def goto_latest_offers(max_swipes=10):
    """上划到Latest offers模块（双语标题 + 品牌图标行完整可见才算到位）"""
    for i in range(max_swipes):
        xml = safe_dump()
        icons = [n for n in parse_nodes(xml) if n["rid"] == PKG + "home_banner_item_logo"]
        # 图标行必须完整可见（底部不超过2150，高度≥120），避免对半截图标或底部tab误操作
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


def reset_brand_row_and_click_seven_eleven():
    """品牌图标行右滑回起点（消除上次选中导致的自动滚动偏移），点击7-ELEVEN"""
    xml = safe_dump()
    icons = [n for n in parse_nodes(xml) if n["rid"] == PKG + "home_banner_item_logo"]
    if not icons:
        print("❌ 未找到品牌图标行")
        return False
    band_cy = icons[0]["cy"]
    for _ in range(3):
        try:
            # 手指从左往右慢拖(steps大)=列表回滚到起点；快滑会带惯性滚过头
            d.swipe(120, band_cy, 900, band_cy, steps=25)
            time.sleep(0.8)
        except Exception as e:
            # 中途切走应用/注入被系统拒绝时跳过复位：
            # 重新拉起应用后图标行本来就回到默认滚动位置
            print(f"图标行复位滑动失败（跳过复位）：{type(e).__name__}")
            break
    xml = safe_dump()
    icons = [n for n in parse_nodes(xml) if n["rid"] == PKG + "home_banner_item_logo"]
    icons.sort(key=lambda n: n["bounds"][0])
    if len(icons) <= BRAND_ICON_INDEX:
        print(f"❌ 复位后可见图标数不足：{len(icons)}")
        return False
    target = icons[BRAND_ICON_INDEX]
    d.click(x=target["cx"], y=target["cy"])
    print(f"已点击品牌图标第{BRAND_ICON_INDEX + 1}个（7-ELEVEN）中心({target['cx']},{target['cy']})")
    time.sleep(2.5)
    return True


def find_target_card_cta(keyword):
    """在筛选结果中按关键词找目标卡片及其Redeem按钮（同列、位于标题下方）"""
    xml = safe_dump()
    nodes = parse_nodes(xml)
    titles = [n for n in nodes if n["rid"] == PKG + "titleTextView" and keyword.lower() in n["text"].lower()]
    if not titles:
        return None
    title = titles[0]
    print(f"找到目标卡片：{title['text']!r}")
    for n in nodes:
        if n["rid"] == PKG + "ctaTextView" and any(n["text"].startswith(p) for p in REDEEM_PREFIXES):
            same_col = abs(n["cx"] - title["cx"]) < 260
            below = n["bounds"][1] > title["bounds"][3]
            if same_col and below:
                print(f"目标卡片Redeem按钮：{n['text']!r} 中心({n['cx']},{n['cy']})")
                return n
    print("❌ 找到卡片但未找到其Redeem按钮")
    return None


def confirm_sheet_redeem():
    """弹层底部点击Redeem确认按钮"""
    deadline = time.time() + 6
    while time.time() < deadline:
        xml = safe_dump()
        buttons = [n for n in parse_nodes(xml)
                   if any(n["text"].startswith(p) for p in REDEEM_PREFIXES)
                   and n["bounds"][1] > 1900]
        if buttons:
            b = buttons[0]
            d.click(x=b["cx"], y=b["cy"])
            print(f"已点击弹层确认按钮 {b['text']!r}({b['cx']},{b['cy']})")
            return True
        time.sleep(1)
    print("❌ 未找到弹层确认按钮")
    return False


def get_balance():
    """读取顶部积分余额文本（如'88,012'），读不到返回None"""
    xml = safe_dump()
    for n in parse_nodes(xml):
        if n["rid"] == PKG + "home_reward_toolbar_collapsed_toolbar_balance":
            mm = re.search(r"[\d,]+", n["text"])
            return mm.group(0) if mm else None
    return None


def redeem_flow():
    print(f"============== YUU SIT 7-Eleven兑换流程开始 ==============")
    print(f"目标卡片关键词：{CARD_TITLE_KEY!r}")

    # 步骤0：从任意子页面自动回到主頁，关闭可能的广告
    if not ensure_home_tab():
        return False
    close_ad_if_any()

    # 步骤1：到达Latest offers
    if not goto_latest_offers():
        return False

    # 步骤2：品牌行复位并点击7-ELEVEN
    if not reset_brand_row_and_click_seven_eleven():
        return False

    # 步骤3：校验筛选结果确实是7-Eleven品牌
    titles = [n["text"] for n in parse_nodes(safe_dump())
              if n["rid"] == PKG + "titleTextView"]
    print(f"筛选结果卡片：{titles}")
    if not any("7-eleven" in t.lower() for t in titles):
        print("❌ 筛选结果中没有7-Eleven卡片，品牌图标可能点错")
        return False

    # 步骤4：找到目标卡片及其Redeem按钮（不在可视区则上划找）
    cta = find_target_card_cta(CARD_TITLE_KEY)
    swipes = 0
    while cta is None and swipes < 5:
        d.swipe_ext("up", scale=0.4)
        time.sleep(1.2)
        cta = find_target_card_cta(CARD_TITLE_KEY)
        swipes += 1
    if cta is None:
        print(f"❌ 未找到标题含{CARD_TITLE_KEY!r}的卡片")
        return False

    balance_before = get_balance()

    # 步骤5：点击卡片Redeem按钮 → 弹层确认
    d.click(x=cta["cx"], y=cta["cy"])
    print(f"已点击卡片Redeem按钮({cta['cx']},{cta['cy']})")
    time.sleep(2.5)
    if not confirm_sheet_redeem():
        return False

    # 步骤6：校验兑换结果——确认后绝不按返回键（成功后弹层会自动关闭；
    # 若再按返回，应用处于根页面时会直接退到桌面）。toast转瞬即逝可能抓不到，
    # 以积分余额下降为准，轮询等待顶栏刷新。
    balance_after = balance_before
    toast_seen = False
    deadline = time.time() + 12
    while True:
        xml = safe_dump()
        toast_seen = any(mk in xml for mk in TOAST_MARKERS)
        bal = get_balance()
        if toast_seen or (bal and balance_before and bal != balance_before):
            balance_after = bal
            break
        if time.time() >= deadline:
            balance_after = bal
            break
        time.sleep(2)
    print(f"toast可见：{toast_seen} | 余额：{balance_before} → {balance_after}")
    if toast_seen or (balance_before and balance_after and balance_after != balance_before):
        print("✅ 兑换成功，券在My coupons可查")
        return True
    print("⚠️ 未检测到明确成功标志，请到My coupons人工确认")
    return False


if __name__ == "__main__":
    ok = redeem_flow()
    print("\n测试结论：", "✅ 兑换成功" if ok else "❌ 兑换失败")

"""YUU SIT 7-Eleven 奖励兑换自动化（卡片类型策略表驱动）

流程：确保主頁 → 上划到Latest offers → 品牌图标行点击7-ELEVEN（CTA横幅文字验证）
     → 筛选结果中按关键词找到目标卡片 → 识别卡片类型 → 按类型的策略执行兑换
     → toast/积分余额双重验证

用法：
  python yuu_redeem.py [卡片标题关键词] [品牌图标序号] [--dry]
  --dry  只完成导航与卡片识别分类，不执行任何点击兑换

卡片类型策略表（CARD_TYPES）：不同类型卡片按钮文案与交互流程不同，
识别顺序自上而下，按钮文本命中第一个类型的模式即按该类型处理：
  claimed              灰色Claimed（已领完），无可执行动作
  points_redeem_sheet  积分兑换类（Redeem 2,000/Redeem 100/兌換…）：
                       点卡片按钮 → 底部弹层 → 再点弹层确认
  redeem_now           直接领取类（Redeem now）：无弹层，toast/余额验证
新增类型只需在表里加一项，无需改流程代码。

已知控件id（2026-12实测）：
  home_banner_item_logo          品牌图标行（纯图片无文字，靠CTA横幅验证品牌）
  textView_banner_service_title/description  品牌CTA横幅（含品牌名，可读）
  titleTextView / ctaTextView    offer卡片标题 / 卡片上的Redeem按钮
  itemRedeemBalanceTextView      兑换确认弹层底部按钮
  close_btn                      PTO全屏广告关闭按钮
"""
import re
import sys
import time

from android_bridge_server import d

# ================= 可配置目标 =================
_args = [a for a in sys.argv[1:] if not a.startswith("--")]
CARD_TITLE_KEY = _args[0] if _args else "CHOCO FUDGE PREMIUM CAKE"
BRAND_ICON_INDEX = int(_args[1]) if len(_args) > 1 else 4  # 复位后第5个=7-ELEVEN
DRY_RUN = "--dry" in sys.argv
BRAND_NAME_MARKER = "7-Eleven"  # CTA横幅文字中用于确认品牌选中的关键字
PKG = "com.dfg.anfield.sit:id/"

# 界面可能被切成繁中/英文，关键标记全部双语
SECTION_MARKERS = ("Latest offers", "最新優惠")
TOAST_MARKERS = ("Reward redeemed", "已兌換", "兌換成功")
HOME_MARKER = PKG + "imgHomeAccount"  # 主页左上角profile图标（id不随语言变）

# ================= 卡片类型策略表 =================
# 新类型加一项即可：button_patterns识别卡片按钮；opens_sheet决定是否需要弹层二次确认
CARD_TYPES = [
    {
        "key": "claimed",
        "desc": "已领完/已兑换（灰色Claimed），无可执行动作",
        "button_patterns": [r"^Claimed$", r"^已領取$", r"^已领取$", r"^已兌換$"],
        "opens_sheet": False,
    },
    {
        "key": "points_redeem_sheet",
        "desc": "积分兑换类（现金券/RO）：卡片按钮 → 底部弹层 → 弹层再确认一次",
        "button_patterns": [r"^(Redeem|兌換)\s*[\d,]+"],
        "opens_sheet": True,
        "sheet_button_patterns": [r"^(Redeem|兌換)\s*[\d,]+"],
    },
    {
        "key": "redeem_now",
        "desc": "直接领取类（Redeem now）：无弹层，点击后toast/余额验证",
        "button_patterns": [r"^(Redeem now|立即兌換)$"],
        "opens_sheet": False,
        "sheet_button_patterns": [r"^(Redeem|兌換)\s*[\d,]+"],
    },
]
ALL_BUTTON_PATTERNS = [p for ct in CARD_TYPES for p in ct["button_patterns"]]

NODE_RE = re.compile(r"<node[^>]*>")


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
    """应用被退到桌面或设备熄屏锁屏时，恢复到可操作状态"""
    for _ in range(4):
        xml = safe_dump()
        if xml and "anfield" in xml:
            return True
        if xml and "systemui" in xml:
            # 熄屏/锁屏/通知栏遮挡：点亮、收起状态栏、解锁（有PIN锁需人工）
            print("设备熄屏/锁屏，尝试唤醒…")
            d.shell("input keyevent 224")       # WAKEUP
            time.sleep(1.2)
            d.shell("cmd statusbar collapse")   # 收起通知栏
            time.sleep(1)
            d.shell("wm dismiss-keyguard")
            time.sleep(1.2)
            d.swipe_ext("up", scale=0.8)        # 无密码锁时上滑解锁
            time.sleep(1)
        print("yuu应用不在前台，重新拉起")
        d.app_start("com.dfg.anfield.sit")
        time.sleep(3.5)
    return False


def close_ad_if_any():
    """PTO广告（close_btn）出现则关闭，返回是否关过"""
    if d(resourceId=PKG + "close_btn").click_exists(timeout=1):
        print("已关闭弹出的PTO广告")
        time.sleep(1.5)
        return True
    return False


def ensure_home_tab(max_steps=6):
    """确保回到主頁：子页面按返回退出；应用卡在无tab栏的异常页面时冷重启恢复；
    应用被退到桌面时自动重新拉起"""
    if not bring_app_foreground():
        print("❌ 无法将yuu应用拉到前台")
        return False
    cold_restarted = False
    for i in range(max_steps):
        xml = safe_dump()
        if "anfield" not in xml:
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


def banner_text():
    """读取品牌CTA横幅文本（标题+描述），用于确认当前选中品牌"""
    xml = safe_dump()
    return " ".join(
        n["text"] for n in parse_nodes(xml)
        if n["rid"] in (PKG + "textView_banner_service_title",
                        PKG + "textView_banner_service_description")
    )


def banner_brand_selected():
    """通过品牌CTA横幅文字（如'7-Eleven CTA'/'at 7-Eleven'）判断目标品牌是否已选中"""
    return BRAND_NAME_MARKER.lower() in banner_text().lower()


def visible_brand_icons(xml=None):
    """当前可见的品牌图标（过滤掉误匹配的其他元素）"""
    xml = xml or safe_dump()
    icons = []
    for n in parse_nodes(xml):
        if n["rid"] != PKG + "home_banner_item_logo":
            continue
        w = n["bounds"][2] - n["bounds"][0]
        h = n["bounds"][3] - n["bounds"][1]
        # 品牌图标尺寸约165x165，位于页面中部；排除 offer卡图/banner图等误匹配
        if w > 60 and 120 <= h <= 300 and 500 <= n["cy"] <= 1600 and n["bounds"][3] <= 2150:
            icons.append(n)
    icons.sort(key=lambda n: n["bounds"][0])
    return icons


def reset_brand_row_to_start():
    """把品牌图标行慢拖回起点；拖动后图标x坐标不变=已到起点（边界）"""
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
            d.swipe(120, band_cy, 900, band_cy, steps=25)  # 慢拖：手指向右=回滚到起点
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


def select_target_brand():
    """选中目标品牌：图标行复位到起点后点击固定位置（起点处第5个=7-ELEVEN），
    点击后用CTA横幅文字验证；横幅不符则报错并输出当前横幅供诊断"""
    if banner_brand_selected():
        print(f"品牌已选中（CTA横幅含{BRAND_NAME_MARKER!r}），无需再点")
        return True
    if not reset_brand_row_to_start():
        print("❌ 品牌图标行未能复位到起点")
        return False
    icons = visible_brand_icons()
    if len(icons) <= BRAND_ICON_INDEX:
        print(f"❌ 起点处可见图标数{len(icons)}不足第{BRAND_ICON_INDEX + 1}个")
        return False
    tgt = icons[BRAND_ICON_INDEX]
    d.click(x=tgt["cx"], y=tgt["cy"])
    print(f"已点击起点处第{BRAND_ICON_INDEX + 1}个品牌图标({tgt['cx']},{tgt['cy']})")
    time.sleep(2.2)
    if banner_brand_selected():
        print(f"✅ 目标品牌{BRAND_NAME_MARKER!r}已选中（CTA横幅验证通过）")
        return True
    print(f"❌ 点击后CTA横幅未出现{BRAND_NAME_MARKER!r}，当前横幅：{banner_text()!r}")
    print("提示：图标行顺序可能由服务端下发变化，请截图确认后调整BRAND_ICON_INDEX")
    return False


def classify_button(text):
    """按策略表识别卡片按钮类型，返回类型dict；不匹配返回None"""
    for ct in CARD_TYPES:
        for p in ct["button_patterns"]:
            if re.match(p, text.strip(), re.I):
                return ct
    return None


def find_target_card(keyword, xml=None):
    """在筛选结果中按关键词找目标卡片，返回(卡片Redeem按钮节点, 类型dict)或None"""
    xml = xml if xml is not None else safe_dump()
    ns = parse_nodes(xml)
    titles = [n for n in ns
              if n["rid"] == PKG + "titleTextView" and keyword.lower() in n["text"].lower()]
    if not titles:
        return None
    title = titles[0]
    print(f"找到目标卡片：{title['text']!r}")
    for n in ns:
        if n["rid"] == PKG + "ctaTextView" and n["text"].strip():
            same_col = abs(n["cx"] - title["cx"]) < 260
            below = n["bounds"][1] > title["bounds"][3]
            if same_col and below:
                ctype = classify_button(n["text"])
                print(f"卡片按钮：{n['text']!r} → 类型：{ctype['key'] if ctype else '未识别'}")
                return (n, ctype)
    return None


def confirm_sheet_redeem(patterns, timeout=8):
    """弹层底部点击确认按钮（文案按类型策略匹配）；弹层未出现返回False。
    两个关键点（实测教训）：
    1. 弹层首次打开时有'Gift to friend'送朋友引导动画遮挡，立即点击会被
       引导层吃掉——定位到按钮后先等引导播完再点；
    2. 点击后校验按钮是否消失，未消失说明点击未生效，补点一次（最多一次）"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        xml = safe_dump()
        btns = [n for n in parse_nodes(xml)
                if any(re.match(p, n["text"].strip(), re.I) for p in patterns)
                and n["bounds"][1] > 1900]
        if btns:
            time.sleep(2.5)  # 等送朋友引导动画播放完毕，避免点击被引导层吃掉
            xml = safe_dump()
            btns = [n for n in parse_nodes(xml)
                    if any(re.match(p, n["text"].strip(), re.I) for p in patterns)
                    and n["bounds"][1] > 1900]
            if not btns:
                return True  # 引导等待期间弹层已关闭（可能已直接兑换成功）
            b = btns[0]
            d.click(x=b["cx"], y=b["cy"])
            print(f"已点击弹层确认按钮 {b['text']!r}({b['cx']},{b['cy']})")
            time.sleep(2)
            still = [n for n in parse_nodes(safe_dump())
                     if any(re.match(p, n["text"].strip(), re.I) for p in patterns)
                     and n["bounds"][1] > 1900]
            if still:
                s = still[0]
                print(f"确认按钮仍在（首次点击未生效），补点一次({s['cx']},{s['cy']})")
                d.click(x=s["cx"], y=s["cy"])
                time.sleep(2)
            return True
        time.sleep(1)
    print("弹层未出现（该类型可能无需二次确认），继续验证结果")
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
    print("============== YUU SIT 7-Eleven兑换流程开始 ==============")
    print(f"目标卡片关键词：{CARD_TITLE_KEY!r}" + ("（DRY RUN，不实际点击）" if DRY_RUN else ""))

    # 步骤0：USB供电时保持屏幕常亮（防止自动化中途熄屏锁屏），再恢复到主頁
    d.shell("svc power stayon true")
    if not ensure_home_tab():
        return False
    close_ad_if_any()

    # 步骤1：到达Latest offers
    if not goto_latest_offers():
        return False

    # 步骤2：选中目标品牌（CTA横幅验证，不赌图标位置）
    if not select_target_brand():
        return False

    # 步骤3：校验筛选结果确实是7-Eleven品牌
    titles = [n["text"] for n in parse_nodes(safe_dump())
              if n["rid"] == PKG + "titleTextView"]
    print(f"筛选结果卡片：{titles}")
    if not any("7-eleven" in t.lower() for t in titles):
        print("❌ 筛选结果中没有7-Eleven卡片，品牌可能选错")
        return False

    # 步骤4：找到目标卡片并识别类型；滚动搜索时区分"残缺层级"与"确实没匹配"：
    # 层级里完全没有卡片节点=渲染未完成，等待重读而不是继续滑（防止滑过头来回找）
    found = find_target_card(CARD_TITLE_KEY)
    swipes = 0
    stale = 0
    while found is None and swipes < 6:
        xml = safe_dump()
        if "titleTextView" not in xml:
            stale += 1
            if stale >= 2:
                stale = 0
                swipes += 1
                d.swipe_ext("up", scale=0.4)
                time.sleep(1.2)
            continue
        stale = 0
        found = find_target_card(CARD_TITLE_KEY, xml)
        if found is None:
            swipes += 1
            d.swipe_ext("up", scale=0.4)
            time.sleep(1.2)
    if found is None:
        print(f"❌ 未找到标题含{CARD_TITLE_KEY!r}的卡片")
        return False
    cta, ctype = found
    if ctype is None:
        print(f"❌ 按钮文案{cta['text']!r}不在策略表中，请在CARD_TYPES里新增该类型")
        return False

    # 步骤5：按类型处理
    if ctype["key"] == "claimed":
        print("✅ 该卡片已领完（Claimed），无需兑换")
        return True
    if DRY_RUN:
        print(f"DRY RUN：识别为{ctype['key']}类型，跳过实际点击")
        return True

    balance_before = get_balance()
    d.click(x=cta["cx"], y=cta["cy"])
    print(f"已点击卡片按钮 {cta['text']!r}({cta['cx']},{cta['cy']})")
    time.sleep(2.5)
    if ctype.get("opens_sheet"):
        confirm_sheet_redeem(ctype.get("sheet_button_patterns", ALL_BUTTON_PATTERNS))

    # 步骤6：校验兑换结果——确认后不按返回键（成功后弹层自动关闭；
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

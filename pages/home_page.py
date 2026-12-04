"""主页/offer列表页：品牌图标行、CTA横幅、offer卡片搜索与类型分类。

关键控件id（2026-12实测）：
  home_banner_item_logo                     品牌图标（纯图片，行会随选中自动滚动居中）
  textView_banner_service_title/description 品牌CTA横幅（'Shop Now!'/'at {品牌}'）
  titleTextView / ctaTextView               offer卡片标题 / 卡片上的Redeem按钮
  home_reward_toolbar_collapsed_toolbar_balance  顶栏积分余额（弹层打开期间不刷新）
"""
import re
import time

from core.device import PKG, d, parse_nodes, safe_dump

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


def classify_button(text):
    """按策略表识别卡片按钮类型，返回类型dict；不匹配返回None"""
    for ct in CARD_TYPES:
        for p in ct["button_patterns"]:
            if re.match(p, text.strip(), re.I):
                return ct
    return None


def banner_text():
    """读取品牌CTA横幅文本（标题+描述），用于确认当前选中品牌"""
    xml = safe_dump()
    return " ".join(
        n["text"] for n in parse_nodes(xml)
        if n["rid"] in (PKG + "textView_banner_service_title",
                        PKG + "textView_banner_service_description")
    )


def select_target_brand(marker="7-Eleven", max_brand_tries=14):
    """选中目标品牌：图标行顺序由服务端动态下发且会自动滚动居中，位置不可赌。
    确定性策略：线性向右遍历——起点窗口内按序号逐个点击；试完可见图标后
    每轮向右滚动图标行换一批新品牌、点最右侧可见图标继续；
    以筛选结果卡片标题是否包含品牌名作为选中的唯一可靠判据
    （CTA横幅'at {品牌}'只在部分场景渲染，不能作为判据）"""
    tried = 0
    for _ in range(max_brand_tries):
        xml = safe_dump()
        titles = [n["text"] for n in parse_nodes(xml)
                  if n["rid"] == PKG + "titleTextView"]
        if any(marker.lower() in t.lower() for t in titles):
            print(f"✅ 目标品牌{marker!r}已选中（筛选结果验证，第{tried}个图标命中）")
            return True
        icons = visible_brand_icons()
        if not icons:
            print("❌ 可见区域没有品牌图标")
            return False
        if tried < len(icons):
            tgt = icons[tried]  # 起点窗口内按序号逐个试
        else:
            # 起点窗口的图标试完了：向右滚动图标行换一批，点最右侧可见图标
            band_cy = icons[len(icons) // 2]["cy"]
            try:
                d.swipe(900, band_cy, 150, band_cy, steps=25)
            except Exception as e:
                print(f"图标行滚动失败：{type(e).__name__}")
                return False
            time.sleep(1)
            icons = visible_brand_icons()
            if not icons:
                print("❌ 滚动后无可见品牌图标")
                return False
            tgt = icons[-1]
        d.click(x=tgt["cx"], y=tgt["cy"])
        tried += 1
        print(f"第{tried}个品牌图标({tgt['cx']},{tgt['cy']})点击后验证筛选结果…")
        time.sleep(2.5)
    print(f"❌ {max_brand_tries}个品牌都试过仍未命中{marker!r}（已遍历到列表右侧）")
    return False


def visible_brand_icons(xml=None):
    """当前可见的品牌图标（按尺寸/位置过滤掉offer卡图、banner图等误匹配元素）"""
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
    """把品牌图标行慢拖回起点；拖动后图标x坐标不变=已到起点（边界）。
    注意：d.swipe是'手指起点→终点'，手指向右慢拖才是回滚；快滑带惯性会滚过头"""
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


def click_brand_icon(index):
    """点击起点处第index+1个品牌图标，返回图标节点；不足则返回None"""
    icons = visible_brand_icons()
    if len(icons) <= index:
        print(f"❌ 可见图标数{len(icons)}不足第{index + 1}个")
        return None
    tgt = icons[index]
    d.click(x=tgt["cx"], y=tgt["cy"])
    print(f"已点击品牌图标第{index + 1}个({tgt['cx']},{tgt['cy']})")
    time.sleep(2.2)
    return tgt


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


def get_balance():
    """读取顶栏积分余额文本（如'88,012'），读不到返回None。
    注意：弹层打开期间顶栏不刷新，验证余额需在弹层关闭后或冷重启后"""
    xml = safe_dump()
    n = next((n for n in parse_nodes(xml)
              if n["rid"] == PKG + "home_reward_toolbar_collapsed_toolbar_balance"), None)
    if not n:
        return None
    mm = re.search(r"[\d,]+", n["text"])
    return mm.group(0) if mm else None


def click_shop_now_banner():
    """点击品牌CTA横幅本体（横幅标题文案不固定：'Shop now'/'Shop Now!'，点卡片坐标）"""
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
    cx = (title["cx"] + desc["cx"]) // 2
    cy = (title["bounds"][1] + desc["bounds"][3]) // 2
    d.click(x=cx, y=cy)
    print(f"已点击Shop Now横幅({cx},{cy})")
    time.sleep(2.5)
    return True

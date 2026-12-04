"""YUU SIT 7-Eleven 积分兑换自动化（卡片类型策略表驱动）

业务流入口：页面操作在 pages/，通用能力在 core/。
流程：主頁 → Latest offers → 品牌图标行复位并点击7-ELEVEN（CTA横幅验证）
     → 滚动搜索目标卡片 → 按CARD_TYPES策略识别类型执行兑换
     → toast/积分余额双重验证

用法：
  python yuu_redeem.py [卡片标题关键词] [品牌图标序号] [--dry]
  --dry  只完成导航与卡片识别分类，不执行任何点击兑换

CARD_TYPES 策略表与卡片控件id见 pages/home_page.py；
弹层控件与引导动画坑位见 pages/redeem_sheet.py。
"""
import sys
import time

from core.device import PKG, d, parse_nodes, safe_dump
from core.navigator import close_ad_if_any, ensure_home_tab, goto_latest_offers
from pages.home_page import (ALL_BUTTON_PATTERNS, find_target_card, get_balance,
                             select_target_brand)
from pages.redeem_sheet import confirm_sheet_redeem

_args = [a for a in sys.argv[1:] if not a.startswith("--")]
CARD_TITLE_KEY = _args[0] if _args else "CHOCO FUDGE PREMIUM CAKE"
DRY_RUN = "--dry" in sys.argv
TOAST_MARKERS = ("Reward redeemed", "已兌換", "兌換成功")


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

    # 步骤2：选中目标品牌（逐个点击可见图标+筛选结果验证，行顺序动态不赌位置）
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

    # 步骤6：校验兑换结果——确认后不按返回键（成功后弹层会自动关闭；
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

"""YUU SIT 送朋友(Gift to friend)流程自动化

业务流入口：页面操作在 pages/redeem_sheet.py，通用能力在 core/。
流程：
  1. 主页 → Latest offers → 选中7-ELEVEN品牌（CTA横幅验证）
  2. 找到目标卡片（默认'Testing Targeted Retail ticket'）→ 点击卡片上的Redeem按钮
  3. 弹层打开后等引导动画播完 → 拨动'Gift to friend'开关（必须点开关本体）
  4. 点数量'+'加一 → 区号选择器选'+86' → 手机号输入框输入号码 → 收起键盘
  5. 点底部Redeem按钮 → 'Confirm your gift'弹窗 → 点Confirm（处理中有点阵动画，需等待）
  6. 断言：轮询成功文案（toast转瞬即逝，密集采样），余额下降作辅助证据

用法：python yuu_gift.py [卡片标题关键词] [--dry]

实测要点（2026-12）：
  - giftToFriendSwitch自身clickable=True，但中心不在整个LinearLayout的几何中心，
    必须点开关节点自己的bounds中心，点LinearLayout中心会落在标签文字上不生效
  - 开关拨到ON后新增：custom_input_spinner(区号)/giftPhoneNumberEditText(号码)
  - 确认弹窗点Confirm后有点阵加载动画，期间按钮仍可见，不能因此补点重复赠送
"""
import re
import sys
import time

from core.device import d, parse_nodes, safe_dump
from core.navigator import ensure_home_tab, goto_latest_offers
from pages.home_page import find_target_card, get_balance, select_target_brand
from pages.redeem_sheet import (click_bottom_redeem, click_increment,
                                input_phone, select_country_code, toggle_gift_on)

CARD_KEY = sys.argv[1] if sys.argv[1:2] and not sys.argv[1].startswith("--") else "Testing Targeted Retail ticket"
DRY_RUN = "--dry" in sys.argv
COUNTRY_CODE = "+86"
PHONE = "18049779775"
# 成功文案（toast转瞬即逝，需密集采样；余额下降作辅助证据）
SUCCESS_MARKERS = ("Reward redeemed", "Gift sent", "已兌換", "贈送成功", "successfully")

PKG = "com.dfg.anfield.sit:id/"


def scroll_to_card(keyword, max_swipes=8):
    """滚动搜索目标卡片及按钮；残缺层级（无卡片节点）时重读不滑动"""
    found = find_target_card(keyword)
    swipes = 0
    stale = 0
    while found is None and swipes < max_swipes:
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
        found = find_target_card(keyword)
        if found is None:
            swipes += 1
            d.swipe_ext("up", scale=0.4)
            time.sleep(1.2)
    return found


def confirm_gift():
    """'Confirm your gift'弹窗：点Confirm（处理中有点阵动画，弹窗不消失属正常），返回是否点击"""
    deadline = time.time() + 10
    while time.time() < deadline:
        xml = safe_dump()
        if "Confirm your gift" not in xml:
            time.sleep(1)
            continue
        time.sleep(2)  # 等弹窗渲染稳定
        btn = next((n for n in parse_nodes(safe_dump())
                    if re.match(r"^(Confirm|Comfirm)$", n["text"].strip(), re.I)), None)
        if btn:
            d.click(x=btn["cx"], y=btn["cy"])
            print(f"已点击Confirm({btn['cx']},{btn['cy']})，等待处理（点阵动画属正常）…")
            return True
    print("❌ 未出现Confirm your gift弹窗")
    return False


def verify_success(before_balance):
    """断言赠送成功：密集采样成功文案；余额下降作辅助证据"""
    deadline = time.time() + 12
    while time.time() < deadline:
        xml = safe_dump()
        texts = [n["text"] for n in parse_nodes(xml)]
        hit = [t for t in texts if any(m.lower() in t.lower() for m in SUCCESS_MARKERS)]
        if hit:
            print(f"✅ 成功文案可见：{hit}")
            return True
        bal = get_balance()
        if bal and before_balance and bal != before_balance:
            print(f"✅ 余额已变化 {before_balance} → {bal}（赠送生效）")
            return True
        time.sleep(0.5)
    print(f"⚠️ 未见成功文案；余额 {before_balance} → {get_balance()}，请人工确认")
    return False


def gift_flow():
    print("============== YUU SIT 送朋友流程开始 ==============")
    print(f"目标卡片：{CARD_KEY!r} → 赠送给 {COUNTRY_CODE} {PHONE}" + ("（DRY RUN）" if DRY_RUN else ""))

    if not ensure_home_tab():
        return False
    if not goto_latest_offers():
        return False
    if not select_target_brand():
        return False

    btn = scroll_to_card(CARD_KEY)
    if not btn:
        print(f"❌ 未找到卡片{CARD_KEY!r}及其Redeem按钮")
        return False
    if DRY_RUN:
        print("DRY RUN：定位完成，跳过实际操作")
        return True
    cta = btn[0]  # find_target_card 返回 (按钮节点, 类型dict)

    balance_before = get_balance()
    d.click(x=cta["cx"], y=cta["cy"])
    print("已点击卡片Redeem按钮，弹层打开中（含引导动画，稍候）…")
    time.sleep(3)

    if not toggle_gift_on():
        return False
    if not click_increment():
        return False
    if not select_country_code(COUNTRY_CODE):
        return False
    if not input_phone(PHONE):
        return False
    if not click_bottom_redeem():
        return False
    if not confirm_gift():
        return False

    return verify_success(balance_before)


if __name__ == "__main__":
    ok = gift_flow()
    print("\n测试结论：", "✅ 送朋友成功" if ok else "❌ 送朋友流程失败")

"""YUU SIT 送朋友(Gift to friend)流程自动化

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

import uiautomator2 as u2

from yuu_redeem import (ensure_home_tab, goto_latest_offers,
                        parse_nodes, safe_dump, select_target_brand)

PKG = "com.dfg.anfield.sit:id/"
YUU_PKG = "com.dfg.anfield.sit"
CARD_KEY = sys.argv[1] if sys.argv[1:2] and not sys.argv[1].startswith("--") else "Testing Targeted Retail ticket"
DRY_RUN = "--dry" in sys.argv
COUNTRY_CODE = "+86"
PHONE = "18049779775"
# 成功文案（toast转瞬即逝，需密集采样；余额下降作辅助证据）
SUCCESS_MARKERS = ("Reward redeemed", "Gift sent", "已兌換", "贈送成功", "successfully")

NODE_RE = re.compile(r"<node[^>]*>")


def parse_nodes_local(xml):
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
        out.append({"text": attr("text"), "rid": attr("resource-id"),
                    "checked": 'checked="true"' in node,
                    "cx": (l + r) // 2, "cy": (t + b) // 2,
                    "top": t, "bot": b})
    return out


def find_card_button(keyword):
    """找到目标卡片及同列下方Redeem按钮，返回按钮节点或None"""
    xml = safe_dump()
    ns = parse_nodes_local(xml)
    titles = [n for n in ns
              if n["rid"] == PKG + "titleTextView" and keyword.lower() in n["text"].lower()]
    for t in titles:
        for x in ns:
            if (x["rid"] == PKG + "ctaTextView"
                    and any(x["text"].startswith(p) for p in ("Redeem", "兌換"))
                    and abs(x["cx"] - t["cx"]) < 260 and x["top"] > t["bot"]):
                print(f"找到卡片：{t['text']!r} 按钮 {x['text']!r}({x['cx']},{x['cy']})")
                return x
        print("标题可见但按钮未露出，上划继续找")
        return None
    return None


def scroll_to_card(keyword, max_swipes=8):
    """滚动搜索目标卡片及按钮；残缺层级（无卡片节点）时重读不滑动"""
    found = find_card_button(keyword)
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
        found = find_card_button(keyword)
        if found is None:
            swipes += 1
            d.swipe_ext("up", scale=0.4)
            time.sleep(1.2)
    return found


def toggle_gift_on():
    """拨动Gift to friend开关（点开关节点自身中心），返回是否为ON"""
    for _ in range(3):
        sw = next((n for n in parse_nodes_local(safe_dump())
                   if n["rid"] == PKG + "giftToFriendSwitch"), None)
        if not sw:
            time.sleep(1.5)
            continue
        d.click(x=sw["cx"], y=sw["cy"])
        print(f"已点击Gift to friend开关({sw['cx']},{sw['cy']})")
        time.sleep(2)
        sw = next((n for n in parse_nodes_local(safe_dump())
                   if n["rid"] == PKG + "giftToFriendSwitch"), None)
        if sw and sw["checked"]:
            print("开关已拨到ON，送朋友表单已出现")
            return True
        print("开关仍为OFF，重试…")
    print("❌ Gift to friend开关未能拨到ON")
    return False


def click_increment():
    """点击数量+号"""
    xml = safe_dump()
    inc = next((n for n in parse_nodes_local(xml) if n["rid"] == PKG + "increment"), None)
    if not inc:
        print("❌ 未找到数量+按钮")
        return False
    d.click(x=inc["cx"], y=inc["cy"])
    print(f"已点击+号({inc['cx']},{inc['cy']})，数量加一")
    time.sleep(1.5)
    return True


def select_country_code(code="+86"):
    """点开区号选择器，从弹窗选项中选择目标区号"""
    xml = safe_dump()
    spinner = next((n for n in parse_nodes_local(xml)
                    if n["rid"] == PKG + "custom_input_spinner"), None)
    if not spinner:
        print("❌ 未找到区号选择器")
        return False
    d.click(x=spinner["cx"], y=spinner["cy"])
    time.sleep(2)
    for _ in range(3):
        xml = safe_dump()
        opt = next((n for n in parse_nodes_local(xml) if n["text"] == code), None)
        if opt:
            d.click(x=opt["cx"], y=opt["cy"])
            print(f"已选择区号{code}")
            time.sleep(1.5)
            return True
        time.sleep(1)
    print(f"❌ 区号弹窗中未找到{code}")
    return False


def input_phone(number):
    """点击手机号输入框并输入号码，收起键盘"""
    xml = safe_dump()
    edit = next((n for n in parse_nodes_local(xml)
                 if n["rid"] == PKG + "giftPhoneNumberEditText"), None)
    if not edit:
        print("❌ 未找到手机号输入框")
        return False
    d.click(x=edit["cx"], y=edit["cy"])
    time.sleep(1.5)
    d.shell(f"input text {number}")
    print(f"已输入手机号{number}")
    time.sleep(1.5)
    d.shell("input keyevent 4")  # 收起键盘
    time.sleep(1.5)
    xml = safe_dump()
    ok = number in xml
    print("号码已填入：" , ok)
    return ok


def click_bottom_redeem():
    """点击弹层底部Redeem按钮"""
    xml = safe_dump()
    btn = next((n for n in parse_nodes_local(xml)
                if n["rid"] == PKG + "itemRedeemBalanceTextView"
                and n["bot"] > 1900), None)
    if not btn:
        btn = next((n for n in parse_nodes_local(xml)
                    if any(n["text"].startswith(p) for p in ("Redeem", "兌換"))
                    and n["bot"] > 1900), None)
    if not btn:
        print("❌ 未找到底部Redeem按钮")
        return False
    d.click(x=btn["cx"], y=btn["cy"])
    print(f"已点击底部按钮 {btn['text']!r}({btn['cx']},{btn['cy']})")
    return True


def confirm_gift():
    """'Confirm your gift'弹窗：点Confirm（处理中有点阵动画，弹窗不消失属正常），返回是否点击"""
    deadline = time.time() + 10
    while time.time() < deadline:
        xml = safe_dump()
        if "Confirm your gift" not in xml:
            time.sleep(1)
            continue
        time.sleep(2)  # 等弹窗渲染稳定
        btn = next((n for n in parse_nodes_local(safe_dump())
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
        texts = [n["text"] for n in parse_nodes_local(xml)]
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


def get_balance():
    xml = safe_dump()
    n = next((n for n in parse_nodes_local(xml)
              if n["rid"] == PKG + "home_reward_toolbar_collapsed_toolbar_balance"), None)
    if not n:
        return None
    mm = re.search(r"[\d,]+", n["text"])
    return mm.group(0) if mm else None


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

    balance_before = get_balance()
    d.click(x=btn["cx"], y=btn["cy"])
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


d = u2.connect()

if __name__ == "__main__":
    ok = gift_flow()
    print("\n测试结论：", "✅ 送朋友成功" if ok else "❌ 送朋友流程失败")

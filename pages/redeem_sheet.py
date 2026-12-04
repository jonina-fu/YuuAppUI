"""兑换/赠送弹层：Gift to friend开关、数量、区号、手机号、底部Redeem、确认按钮。

关键控件id（2026-12实测）：
  giftToFriendSwitch                Gift to friend开关（自身clickable；点其父容器
                                    LinearLayout的几何中心会落在标签文字上不生效）
  increment / decrement             数量加减
  custom_input_spinner              区号选择器（点击弹出+852/+853/+86选项）
  giftPhoneNumberEditText           收礼人手机号输入框
  giftMessageEditText               赠言输入框（有默认文案与字数限制）
  itemRedeemBalanceTextView         弹层底部Redeem按钮（金额随数量变化）
  touch_outside                     弹层外部区域（点击可安全关闭弹层）

实测坑位：
  - 弹层首次打开有'Gift to friend'引导动画遮挡，立即点击会被引导层吃掉——
    定位到按钮后先等引导播完再点（confirm_sheet_redeem 已内置）
  - 点Confirm后有点阵加载动画、弹窗暂不消失属正常处理中，不能补点重复兑换
"""
import time

from core.device import PKG, d, parse_nodes, safe_dump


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
                if n["text"].strip() and n["bounds"][1] > 1900
                and _match_any(n["text"], patterns)]
        if btns:
            time.sleep(2.5)  # 等送朋友引导动画播放完毕，避免点击被引导层吃掉
            xml = safe_dump()
            btns = [n for n in parse_nodes(xml)
                    if n["text"].strip() and n["bounds"][1] > 1900
                    and _match_any(n["text"], patterns)]
            if not btns:
                return True  # 引导等待期间弹层已关闭（可能已直接兑换成功）
            b = btns[0]
            d.click(x=b["cx"], y=b["cy"])
            print(f"已点击弹层确认按钮 {b['text']!r}({b['cx']},{b['cy']})")
            time.sleep(2)
            still = [n for n in parse_nodes(safe_dump())
                     if n["text"].strip() and n["bounds"][1] > 1900
                     and _match_any(n["text"], patterns)]
            if still:
                s = still[0]
                print(f"确认按钮仍在（首次点击未生效），补点一次({s['cx']},{s['cy']})")
                d.click(x=s["cx"], y=s["cy"])
                time.sleep(2)
            return True
        time.sleep(1)
    print("弹层未出现（该类型可能无需二次确认），继续验证结果")
    return False


def _match_any(text, patterns):
    import re
    return any(re.match(p, text.strip(), re.I) for p in patterns)


def toggle_gift_on():
    """拨动Gift to friend开关到ON（必须点开关节点自身中心），返回是否为ON"""
    for _ in range(3):
        sw = next((n for n in parse_nodes(safe_dump())
                   if n["rid"] == PKG + "giftToFriendSwitch"), None)
        if not sw:
            time.sleep(1.5)
            continue
        d.click(x=sw["cx"], y=sw["cy"])
        print(f"已点击Gift to friend开关({sw['cx']},{sw['cy']})")
        time.sleep(2)
        sw = next((n for n in parse_nodes(safe_dump())
                   if n["rid"] == PKG + "giftToFriendSwitch"), None)
        if sw and sw["checked"]:
            print("开关已拨到ON，送朋友表单已出现")
            return True
        print("开关仍为OFF，重试…")
    print("❌ Gift to friend开关未能拨到ON")
    return False


def click_increment():
    """点击数量+号（数量加一）"""
    xml = safe_dump()
    inc = next((n for n in parse_nodes(xml) if n["rid"] == PKG + "increment"), None)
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
    spinner = next((n for n in parse_nodes(xml)
                    if n["rid"] == PKG + "custom_input_spinner"), None)
    if not spinner:
        print("❌ 未找到区号选择器")
        return False
    d.click(x=spinner["cx"], y=spinner["cy"])
    time.sleep(2)
    for _ in range(3):
        xml = safe_dump()
        opt = next((n for n in parse_nodes(xml) if n["text"] == code), None)
        if opt:
            d.click(x=opt["cx"], y=opt["cy"])
            print(f"已选择区号{code}")
            time.sleep(1.5)
            return True
        time.sleep(1)
    print(f"❌ 区号弹窗中未找到{code}")
    return False


def input_phone(number):
    """点击手机号输入框并输入号码，随后收起键盘"""
    xml = safe_dump()
    edit = next((n for n in parse_nodes(xml)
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
    ok = number in safe_dump()
    print("号码已填入：", ok)
    return ok


def click_bottom_redeem():
    """点击弹层底部Redeem按钮（金额随数量变化，如'Redeem 1,000'）"""
    xml = safe_dump()
    btn = next((n for n in parse_nodes(xml)
                if n["rid"] == PKG + "itemRedeemBalanceTextView"
                and n["bot"] > 1900), None)
    if not btn:
        btn = next((n for n in parse_nodes(xml)
                    if any(n["text"].startswith(p) for p in ("Redeem", "兌換"))
                    and n["bot"] > 1900), None)
    if not btn:
        print("❌ 未找到底部Redeem按钮")
        return False
    d.click(x=btn["cx"], y=btn["cy"])
    print(f"已点击底部按钮 {btn['text']!r}({btn['cx']},{btn['cy']})")
    return True

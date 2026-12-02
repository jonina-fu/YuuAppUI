"""YUU SIT 退出登录自动化流程

前置条件：设备已登录（首页可见 My coupons）
流程：首页左上角profile icon → Account页 → 右上角设置icon → 滑到底 → 点击Logout → 校验回到登录页
"""
import time

from android_bridge_server import d


def wait_text(text_list, timeout=5) -> bool:
    """等待任一文本出现在页面层级中"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            xml = d.dump_hierarchy()
            if any(t in xml for t in text_list):
                return True
        except Exception as e:
            print(f"读取页面失败：{e}")
        time.sleep(1)
    return False


def logout_flow() -> bool:
    """执行完整退出登录流程，返回是否成功退出"""
    print("============== YUU SIT 退出登录流程开始 ==============")

    # 步骤1：确认处于登录态（首页有My coupons），否则无需退出
    if not wait_text(["My coupons"], timeout=3):
        print("✅ 当前未登录（首页无My coupons），无需执行退出")
        return True

    # 步骤2：点击首页左上角profile icon进入Account页
    # imgHomeAccount非clickable，u2按其中心坐标点击即可；坐标兜底(84,397)
    clicked = d(resourceId="com.dfg.anfield.sit:id/imgHomeAccount").click_exists(timeout=3)
    if not clicked:
        d.click(x=84, y=397)
        print("resourceId未命中，已按坐标点击profile icon")
    time.sleep(2.5)
    if not wait_text(["Account", "賬戶", "账户"], timeout=5):
        print("❌ 未能进入Account页")
        return False
    print("✅ 已进入Account页")

    # 步骤3：点击Account页右上角设置icon
    if not d(resourceId="com.dfg.anfield.sit:id/my_account_setting").click_exists(timeout=3):
        print("❌ 未找到设置icon")
        return False
    time.sleep(2.5)
    print("✅ 已进入Settings页")

    # 步骤4：滑动到页面最底部直到出现Logout（最多8次）
    for i in range(8):
        if wait_text(["Logout", "Log out", "登出"], timeout=1):
            print(f"滑动{i}次后找到Logout按钮")
            break
        d.swipe_ext("up", scale=0.7)
        time.sleep(1.2)
    else:
        print("❌ 滑动到底部仍未找到Logout按钮")
        return False

    # 步骤5：点击Logout（实测无确认弹窗，点击后直接回到登录前页面）
    clicked = False
    for t in ("Logout", "Log out", "登出"):
        if d(text=t).exists(timeout=1):
            d(text=t).click()
            clicked = True
            break
    if not clicked:
        print("❌ Logout按钮点击失败")
        return False
    time.sleep(3)

    # 步骤6：校验已回到登录前页面（出现Sign up / Log in入口）
    if wait_text(["Log in", "Sign up", "登入"], timeout=6):
        print("✅ 退出登录成功，已回到登录页")
        return True
    print("❌ 点击Logout后未回到登录页")
    return False


if __name__ == "__main__":
    ok = logout_flow()
    print("\n测试结论：", "✅ 退出登录成功" if ok else "❌ 退出登录失败")

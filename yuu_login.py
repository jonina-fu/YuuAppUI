import time
import re
import requests
from dotenv import load_dotenv
from android_bridge_server import d,close_fullscreen_ad
from get_yuu_otp import get_sms_otp

# 加载环境配置
load_dotenv()
BRIDGE_SERVER_URL = "http://localhost:8766"

# 全局存储测试步骤记录，用于最后汇总报告
test_records = []
is_all_pass = True


def reset_test_records():
    """重试轮开始前清空上一轮记录，汇总报告只反映最终一轮的真实结果"""
    global is_all_pass
    test_records.clear()
    is_all_pass = True


def print_step_log(step_num: int, operate_name: str, result: str, detail: str):
    """统一打印步骤日志，记录测试结果，失败标记全局失败"""
    global is_all_pass
    record = {
        "step": step_num,
        "operate": operate_name,
        "result": result,
        "detail": detail
    }
    test_records.append(record)
    print(f"\n==================== 步骤{step_num} | {result} ====================")
    print(f"操作：{operate_name}")
    print(f"详情：{detail}")
    if result == "失败":
        is_all_pass = False
    # 强制每步等待2秒
    time.sleep(2)


# -------------------------- 设备操作封装函数 --------------------------
def open_app(package_name: str, step_num: int):
    """启动APP"""
    try:
        resp = requests.post(f"{BRIDGE_SERVER_URL}/open_app", json={"package": package_name}, timeout=20)
        resp_data = resp.json()
        if resp_data.get("code") == 0:
            print_step_log(step_num, f"启动应用{package_name}", "成功", f"服务返回:{resp_data}")
        else:
            print_step_log(step_num, f"启动应用{package_name}", "失败", f"服务返回:{resp_data}")
        return resp_data
    except Exception as e:
        print_step_log(step_num, f"启动应用{package_name}", "失败", f"接口异常：{str(e)}")
        return None


def click_by_text(text: str, step_num: int, desc: str):
    """根据文字点击页面控件"""
    try:
        payload = {"text": text, "id": None}
        resp = requests.post(f"{BRIDGE_SERVER_URL}/click", json=payload, timeout=20)
        resp_data = resp.json()
        if resp_data.get("code") == 0:
            print_step_log(step_num, desc, "成功", f"点击文字「{text}」，返回:{resp_data}")
        else:
            print_step_log(step_num, desc, "失败", f"点击文字「{text}」失败，返回:{resp_data}")
        return resp_data
    except Exception as e:
        print_step_log(step_num, desc, "失败", f"点击接口异常：{str(e)}")
        return None


def input_text_content(input_str: str, step_num: int, desc: str):
    """输入文本到输入框"""
    """
       调用bridge服务输入手机号，失败直接终止脚本
       :param input_str: 待输入手机号
       :param step_num: 步骤编号
       :param desc: 步骤描述
       """
    try:
        url = f"{BRIDGE_SERVER_URL}/input"
        payload = {"text": input_str}
        resp = requests.post(url, json=payload, timeout=40)
        res = resp.json()

        if res.get("code") != 0:
            err_msg = f"输入接口异常：{res.get('msg')}"
            print(f"【步骤{step_num}】{desc} 失败｜{err_msg}")
            raise RuntimeError(err_msg)

        print(f"【步骤{step_num}】{desc} 成功｜已输入内容：{input_str}")
        return res

    except Exception as e:
        err_msg = f"输入手机号异常：{str(e)}"
        print(f"【步骤{step_num}】{desc} 失败｜{err_msg}")
        raise RuntimeError(f"步骤{step_num} 中断：{err_msg}")


def page_text_assert(target_text: str, step_num: int, desc: str) -> bool:
    """页面文本断言，判断文字是否存在"""
    try:
        resp = requests.post(f"{BRIDGE_SERVER_URL}/ocr_check", json={"text": target_text}, timeout=20)
        resp_data = resp.json()
        exist_flag = resp_data.get("exist", False)
        if exist_flag:
            print_step_log(step_num, desc, "成功", f"页面成功识别文字「{target_text}」")
        else:
            print_step_log(step_num, desc, "失败", f"页面未找到文字「{target_text}」")
        return exist_flag
    except Exception as e:
        print_step_log(step_num, desc, "失败", f"断言接口异常：{str(e)}")
        return False

# 分段输入验证码
def input_split_code(input_str: str, step_num: int, desc: str):
    try:
        payload = {"text": input_str}
        resp = requests.post(f"{BRIDGE_SERVER_URL}/input_otp_split", json=payload, timeout=40)
        res = resp.json()
        if res.get("code") != 0:
            err_msg = f"分段验证码输入异常：{res.get('msg')}"
            print(f"【步骤{step_num}】{desc} 失败｜{err_msg}")
            raise RuntimeError(err_msg)
        print(f"【步骤{step_num}】{desc} 成功｜已分段输入验证码 {input_str}")
        return res
    except Exception as e:
        err_msg = f"输入验证码异常：{str(e)}"
        print(f"【步骤{step_num}】{desc} 失败｜{err_msg}")
        raise RuntimeError(f"步骤{step_num} 中断：{err_msg}")


def wait_for_otp_page(max_wait=45):
    """点击获取验证码后，等待OTP输入页就绪；期间reCAPTCHA弹出则先走人机验证

    reCAPTCHA组件可能延迟加载（实测有等了十几秒才弹的情况）：
    循环同时观察OTP输入框与人机验证弹窗，任一出现即处理，直到OTP输入框可点或超时。
    """
    deadline = time.time() + max_wait
    captcha_handled = False
    while time.time() < deadline:
        xml = d.dump_hierarchy()
        if "custom_input_otp" in xml:
            print("验证码输入页已就绪")
            return True
        if not captcha_handled and recaptcha_appeared():
            wait_recaptcha_manual()   # 自动勾选，图片挑战转人工等待
            captcha_handled = True    # 只处理一轮弹窗，避免死循环
            continue
        time.sleep(1.5)
    # 超时：打印页面可见文本帮助定位（如短信频率限制提示）
    xml = d.dump_hierarchy()
    texts = re.findall(r'text="([^"]{4,40})"', xml)
    print(f"等待OTP输入页超时，页面可见文本：{texts[:12]}")
    return "custom_input_otp" in xml


# 各类一次性弹窗的按钮候选（引导跳过、系统权限，兼容中英文）
SKIP_BUTTONS = ("略過", "Skip")
PERMISSION_BUTTONS = ("仅使用期间允许", "允许本次使用", "仅此一次", "While using the app", "Only this time")

# reCAPTCHA 人机验证特征（中英文/简繁兼容，统一小写比较）
RECAPTCHA_KEYWORDS = ("机器人", "機器人", "robot", "recaptcha")


def recaptcha_appeared() -> bool:
    """检测当前页面是否弹出了reCAPTCHA人机验证（reCAPTCHA在WebView中渲染，
    勾选框文字可被无障碍树识别；验证是间歇性弹出的，不弹则直接放行）"""
    try:
        xml = d.dump_hierarchy()
    except Exception as e:
        print(f"读取页面失败，跳过reCAPTCHA检测：{e}")
        return False
    xml_lower = xml.lower()
    return any(kw in xml_lower for kw in RECAPTCHA_KEYWORDS)


def wait_recaptcha_manual(max_wait=180) -> bool:
    """点击获取验证码后处理reCAPTCHA人机验证：先自动勾选，失败转人工等待

    reCAPTCHA 异步加载且非每次出现：先观察几秒确认是否弹出，未弹出直接放行；
    弹出时自动尝试勾选「我不是机器人」（通过与否由Google风控决定），
    勾选被拒转图片挑战时必须人工完成，以验证控件从页面消失为完成标志。
    """
    # reCAPTCHA是异步加载的，先观察几秒确认是否真的弹出，避免误判跳过
    print("检查是否出现reCAPTCHA人机验证…")
    deadline = time.time() + 6
    appeared = False
    while time.time() < deadline:
        if recaptcha_appeared():
            appeared = True
            break
        time.sleep(1)
    if not appeared:
        print("未检测到reCAPTCHA人机验证，自动继续")
        return False

    print("\n" + "=" * 50)
    print(">>> 检测到reCAPTCHA人机验证，正在尝试自动勾选「我不是机器人」…")
    print("=" * 50 + "\n")
    try_click_recaptcha_checkbox()
    time.sleep(3)

    challenge_hinted = False   # 已提示过图片挑战需人工完成
    manual_hinted = False      # 已提示过自动勾选未通过需人工勾选
    start = time.time()
    while time.time() - start < max_wait:
        try:
            xml = d.dump_hierarchy()
            xml_lower = xml.lower()
            still_there = any(kw in xml_lower for kw in RECAPTCHA_KEYWORDS)
            # 自动勾选被风控拒绝会转图片挑战（选红绿灯/汽车等），只能人工完成
            if still_there and not challenge_hinted and (
                "select all" in xml_lower or "verify" in xml_lower or "请完成" in xml
            ):
                challenge_hinted = True
                print(">>> 自动勾选触发了图片挑战，请在手机上手动完成图片挑战…")
            elif still_there and not challenge_hinted and not manual_hinted \
                    and time.time() - start > 12:
                manual_hinted = True
                print(">>> 自动勾选未通过，请在手机上手动勾选「我不是机器人」…")
        except Exception:
            still_there = True  # 读取失败按仍在验证处理，避免误判提前放行
        if not still_there:
            time.sleep(2)  # 等页面跳转稳定
            print("验证完成，脚本自动继续\n")
            return True
        time.sleep(2)
    print("等待人工验证超时，继续尝试后续流程")
    return False


def try_click_recaptcha_checkbox():
    """最佳尝试自动勾选reCAPTCHA「我不是机器人」复选框

    先按无障碍树找复选框节点（中英文），找不到再按弹窗内勾选框的比例坐标点击。
    点击是否被风控放行不由脚本决定：通过则弹窗自动关闭继续流程，
    被拒则转图片挑战或保持原样，由wait_recaptcha_manual继续等待人工处理。
    """
    for selector in (
        dict(text="I'm not a robot"),
        dict(text="我不是机器人"),
        dict(textContains="not a robot"),
        dict(textContains="机器人"),
        dict(descriptionContains="not a robot"),
    ):
        try:
            node = d(**selector)
            if node.exists(timeout=1):
                node.click()
                print(f"已自动点击reCAPTCHA复选框（匹配：{selector}）")
                return True
        except Exception:
            continue
    # 兜底：勾选框在验证弹窗左侧居中位置（对应920x2000截图中约(143,1077)）
    try:
        w, h = d.window_size()
        d.click(x=int(w * 0.155), y=int(h * 0.539))
        print("已按比例坐标点击reCAPTCHA复选框")
        return True
    except Exception as e:
        print(f"自动点击reCAPTCHA复选框失败：{e}")
        return False


def click_if_any(candidates, wait=0.5) -> bool:
    """依次尝试候选文字，命中即点击"""
    for t in candidates:
        if d(text=t).exists(timeout=wait):
            d(text=t).click()
            print(f"已点击弹窗按钮「{t}」")
            time.sleep(2)
            return True
    return False


def click_any_text(candidates: list, step_num: int, desc: str) -> bool:
    """依次尝试候选文字点击（兼容中英文界面），命中任一即成功"""
    for t in candidates:
        try:
            if d(text=t).click_exists(timeout=2):
                print_step_log(step_num, desc, "成功", f"点击文字「{t}」")
                return True
        except Exception as e:
            print(f"点击「{t}」异常：{e}")
    print_step_log(step_num, desc, "失败", f"未找到可点击文字：{candidates}")
    return False


def handle_post_login_setup(max_rounds=10) -> bool:
    """处理登录后的一次性设置页：语言选择弹窗、引导页、系统权限弹窗，直到主页出现或超时"""
    for _ in range(max_rounds):
        try:
            xml = d.dump_hierarchy()
            if "My coupons" in xml:
                return True
            if d(text="English - 英文").exists(timeout=0.5):
                d(text="English - 英文").click()
                time.sleep(1)
                d(text="確定").click_exists(timeout=2)
                print("已选择语言 English 并确认")
                time.sleep(2)
                continue
            if click_if_any(SKIP_BUTTONS) or click_if_any(PERMISSION_BUTTONS):
                continue
            time.sleep(1.5)
        except Exception as e:
            print(f"处理登录后设置异常：{e}")
            time.sleep(1.5)
    return "My coupons" in d.dump_hierarchy()


def dismiss_intro(max_rounds=8) -> bool:
    """关闭启动阶段的引导页/语言弹窗/权限弹窗，直到出现登录入口或主页"""
    for _ in range(max_rounds):
        try:
            if "My coupons" in d.dump_hierarchy():
                return True
            if d(text="English - 英文").exists(timeout=0.5):
                d(text="English - 英文").click()
                time.sleep(1)
                d(text="確定").click_exists(timeout=2)
                print("已选择语言 English 并确认")
                time.sleep(2)
                continue
            if click_if_any(SKIP_BUTTONS) or click_if_any(PERMISSION_BUTTONS):
                continue
            if d(text="Log in").exists(timeout=0.5) or d(text="登入").exists(timeout=0.5):
                return True
            time.sleep(1.5)
        except Exception as e:
            print(f"处理引导页异常：{e}")
            time.sleep(1.5)
    return "My coupons" in d.dump_hierarchy()


# -------------------------- 主测试流程执行 --------------------------
if __name__ == "__main__":
    print("============== YUU SIT 登录自动化测试开始 ==============")

    def login_flow(step: int) -> int:
        """执行一轮登录操作（引导页→登录入口→区号→手机号→验证码→登录按钮），返回下一个步骤号"""
        # 先跳过首次启动的引导页/语言弹窗
        dismiss_intro()

        # 点击登录入口（中英文兼容）
        click_any_text(["Log in", "登入"], step, "点击登录入口进入手机号登录页")
        step += 1

        # 先点开区号下拉弹窗，再选+86
        click_by_text(text="+852", step_num=step, desc="打开区号下拉弹窗")
        step += 1
        time.sleep(2)
        click_by_text(text="+86", step_num=step, desc="选中区号+86")
        step += 1
        time.sleep(2)

        # 激活输入框后输入手机号
        d(className="android.widget.EditText").click_exists(timeout=3)
        input_text_content(input_str="13613008664", step_num=step, desc="输入手机号")
        step += 1
        time.sleep(2)

        # 点击获取验证码；等待OTP输入页就绪（reCAPTCHA可能延迟弹出，出现则先人机验证）
        click_any_text(["Get verification code", "獲取驗證碼"], step, "点击获取验证码按钮")
        step += 1
        if not wait_for_otp_page(max_wait=45):
            # 首次等待失败：收起键盘后重试一次获取验证码
            d.shell("input keyevent 4")
            time.sleep(1.5)
            click_any_text(["Get verification code", "獲取驗證碼"], step, "收起键盘后重试点击获取验证码")
            step += 1
            if not wait_for_otp_page(max_wait=45):
                print_step_log(step, "等待验证码输入页", "失败", "OTP输入框一直未出现")
                raise RuntimeError("OTP输入框一直未出现，无法输入验证码")

        # 请求验证码接口并填入
        otp_res = get_sms_otp("+8613613008664")
        otp_code = str(otp_res.get("Token")).strip()
        print("短信真实验证码：", otp_code)
        input_split_code(input_str=otp_code, step_num=step, desc="输入短信验证码")
        step += 1
        time.sleep(1.2)

        # 点击登录按钮（中英文兼容）
        click_any_text(["Login", "登入"], step, "点击登录按钮")
        step += 1
        time.sleep(2)
        return step

    # 步骤1：打开Yuu SIT，包名com.dfg.anfield.sit
    open_app(package_name="com.dfg.anfield.sit", step_num=1)

    step = 2
    for attempt in (1, 2):
        try:
            step = login_flow(step)
            break
        except RuntimeError as e:
            print(f"\n>>> 第{attempt}轮登录尝试中断：{e}")
            if attempt == 1:
                print(">>> 重启应用后自动重试 <<<\n")
                open_app(package_name="com.dfg.anfield.sit", step_num=step)
                step += 1
            reset_test_records()

    # 关闭全屏广告，处理登录后一次性设置（语言弹窗/引导页）
    close_fullscreen_ad(d, wait_sec=10)
    handle_post_login_setup()
    # page take over广告可能在设置处理完后才延迟弹出，再兜底关一次
    close_fullscreen_ad(d, wait_sec=5)

    # 首次安装/清数据后，登录可能被一次性设置中断并弹回登录页，自动补一轮
    xml = d.dump_hierarchy()
    if "My coupons" not in xml and ("登入" in xml or "Log in" in xml):
        print("\n>>> 登录被初始设置弹回登录页，自动重试登录 <<<\n")
        reset_test_records()
        try:
            step = login_flow(step)
            close_fullscreen_ad(d, wait_sec=10)
            handle_post_login_setup()
            close_fullscreen_ad(d, wait_sec=5)
        except RuntimeError as e:
            print(f"重试登录中断：{e}")

    # 登录后可能停在被推入的子页面（如Coupon history，无底部Tab），
    # 且每次重新进入首页都可能再次弹出PTO广告。循环处理直到看到My coupons：
    # 有广告（close_btn id/文字/desc可识别）先关广告；无广告又不在首页则按返回键
    for _ in range(4):
        if "My coupons" in d.dump_hierarchy():
            break
        if close_fullscreen_ad(d, wait_sec=3):
            continue
        d.shell("input keyevent 4")
        time.sleep(1.5)

    # 最终断言：页面包含「My coupons」
    page_text_assert(target_text="My coupons", step_num=step, desc="登录成功断言：校验页面存在My coupons")

    # ===================== 输出完整测试汇总报告 =====================
    print("\n\n==================== 测试执行汇总报告 ====================")
    for record in test_records:
        print(f"步骤{record['step']:2d} | {record['result']:<4} | {record['operate']:<40} | {record['detail']}")

    if is_all_pass:
        print("\n✅ 测试结论：全部步骤执行通过，登录流程测试成功")
    else:
        print("\n❌ 测试结论：存在失败步骤，登录流程测试不通过，请查看上方失败日志")
from flask import Flask, request, jsonify
import uiautomator2 as u2
import adbutils
import time

app = Flask(__name__)
# 校验ADB设备
adb = adbutils.AdbClient()
devices = adb.device_list()
if not devices:
    print("【错误】未检测到任何安卓设备，请连接手机并开启USB调试！")
    exit(1)
d = u2.connect(serial=devices[0].serial)
print(f"已连接设备序列号：{devices[0].serial}")

# 全局统一异常捕获，所有接口报错都返回JSON
@app.errorhandler(Exception)
def handle_exception(e):
    return jsonify({"code": -1, "msg": f"服务内部异常：{str(e)}"}), 200

@app.route("/open_app", methods=["POST"])
def open_app():
    data = request.json
    pkg = data["package"]
    d.app_start(pkg, stop=True)
    time.sleep(2)
    return jsonify({"code": 0, "msg": "应用启动成功"})

@app.route("/click", methods=["POST"])
def click():
    data = request.json
    clicked = False
    if data.get("text"):
        clicked = d.xpath(f"//*[@text='{data['text']}']").click_exists(timeout=3)
    elif data.get("id"):
        clicked = d(resourceId=data["id"]).click_exists(timeout=3)
    time.sleep(1)
    if clicked:
        return jsonify({"code": 0, "msg": "点击完成"})
    return jsonify({"code": -1, "msg": "未找到可点击控件"})

@app.route("/input", methods=["POST"])
def input_text():
    try:
        req_data = request.get_json()
        text = req_data.get("text", "")
        if not text:
            return jsonify({"code": -1, "msg": "输入内容不能为空"})

        # 优先尝试激活输入框，双重匹配提升命中率
        edit_text = d(className="android.widget.EditText").wait(timeout=3)
        time.sleep(1.5)

        # 清空原有文字
        d.shell("input keyevent 123")
        time.sleep(0.4)
        d.shell("input keyevent 67")
        time.sleep(0.4)

        # 加长单字符间隔，防止模拟器丢字符
        for char in text:
            d.shell(f"input text {char}")
            time.sleep(0.35)
        time.sleep(1.2)

        # 点击空白关闭软键盘
        d.click(x=80, y=150)
        time.sleep(1.2)

        return jsonify({"code": 0, "msg": f"输入完成并关闭键盘：{text}"})
    except Exception as e:
        return jsonify({"code": -1, "msg": f"输入失败：{str(e)}"})

# 输入验证码（当前APP版本为单个输入框 custom_input_otp，整串输入）
@app.route("/input_otp_split", methods=["POST"])
def input_otp_split():
    try:
        req_data = request.get_json()
        code = req_data.get("text", "")
        # 兼容调用方直接传接口返回的dict，取Token字段
        if isinstance(code, dict):
            code = code.get("Token", "")
        code = str(code).strip()
        if not code:
            return jsonify({"code": -1, "msg": "验证码不能为空"})

        # 定位验证码输入框：优先resourceId精确匹配，兜底取页面EditText，click_exists存在即点击
        clicked = d(resourceId="com.dfg.anfield.sit:id/custom_input_otp").click_exists(timeout=3)
        if not clicked:
            clicked = d(className="android.widget.EditText").click_exists(timeout=3)
        if not clicked:
            return jsonify({"code": -1, "msg": "未找到验证码输入框"})

        time.sleep(0.8)

        # 光标移到末尾后逐位删除，清空残留内容
        d.shell("input keyevent 123")
        time.sleep(0.2)
        for _ in range(len(code) + 4):
            d.shell("input keyevent 67")
            time.sleep(0.1)

        # 逐字符输入，加间隔防止丢字符
        for char in code:
            d.shell(f"input text {char}")
            time.sleep(0.2)

        # 输入完成，按返回键收起软键盘，露出登录按钮
        d.shell("input keyevent 4")
        time.sleep(1.2)
        return jsonify({"code": 0, "msg": f"验证码 {code} 输入完成"})
    except Exception as e:
        return jsonify({"code": -1, "msg": f"验证码输入失败：{str(e)}"})

@app.route("/hide_keyboard", methods=["POST"])
def hide_keyboard():
    try:
        # 模拟返回键，收起软键盘
        d.shell("input keyevent 4")
        time.sleep(0.8)
        return jsonify({"code": 0, "msg": "键盘已收起"})
    except Exception as e:
        return jsonify({"code": -1, "msg": f"收起键盘失败：{str(e)}"})

@app.route("/scroll", methods=["POST"])
def scroll():
    dire = request.json["dir"]
    d.swipe_ext(dire, scale=0.6)
    time.sleep(1)
    return jsonify({"code": 0, "msg": "滑动完成"})

def close_fullscreen_ad(d, wait_sec=12, allow_coordinate_click=False):
    """
    等待并关闭登录后可能弹出的全屏page take over广告（广告不一定每次出现）

    关闭按钮可能是文字叉号、带无障碍描述的图标，或纯图片（层级里无任何标识，
    只能按坐标点），依次尝试，点击成功即返回：
    1. 应用广告容器的resource-id（close_btn，实测PTO广告用这个）
    2. 多种叉号/跳过文字（× ✕ ✖ X Skip 跳过 关闭 Close）
    3. content-desc 含 close/关闭/dismiss 的图标按钮
    4. 右上角比例坐标兜底——默认关闭！无广告时盲点会误触页面其他元素
      （曾把首页点进Coupon history导致断言失败），仅在明确需要时传True启用
    """
    CLOSE_TEXTS = ("×", "✕", "✖", "✗", "Skip", "跳过", "关闭", "Close")
    CLOSE_DESCS = ("close", "关闭", "dismiss")
    # 应用自带广告容器的关闭按钮id（PTO广告实测：ImageView，无文字无desc，只能靠id或坐标）
    AD_CLOSE_IDS = ("com.dfg.anfield.sit:id/close_btn",)
    start = time.time()
    coordinate_tried = False
    while time.time() - start < wait_sec:
        # 方式0：应用广告关闭按钮resource-id（最可靠）
        for rid in AD_CLOSE_IDS:
            try:
                if d(resourceId=rid).exists(timeout=0.3):
                    d(resourceId=rid).click()
                    print(f"已点击广告关闭按钮（resourceId={rid}）")
                    time.sleep(1.5)
                    return True
            except Exception:
                continue
        # 方式1：多种关闭/跳过文字
        for t in CLOSE_TEXTS:
            try:
                if d(textContains=t).exists(timeout=0.3):
                    d(textContains=t).click()
                    print(f"已点击广告关闭按钮「{t}」")
                    time.sleep(1.5)
                    return True
            except Exception:
                continue
        # 方式2：content-desc 关闭按钮
        for desc in CLOSE_DESCS:
            try:
                if d(descriptionContains=desc).exists(timeout=0.3):
                    d(descriptionContains=desc).click()
                    print(f"已点击广告关闭按钮（desc含「{desc}」）")
                    time.sleep(1.5)
                    return True
            except Exception:
                continue
        # 方式4：兜底直接点击右上角比例坐标（默认关闭，需显式启用）
        # （按实测PTO广告close_btn中心(984,179)/1080x2340校准）
        if allow_coordinate_click and not coordinate_tried and time.time() - start > 2:
            coordinate_tried = True
            try:
                w, h = d.window_size()
                d.click(x=int(w * 0.911), y=int(h * 0.0765))
                print("已按右上角比例坐标点击广告关闭按钮")
            except Exception as e:
                print(f"坐标点击广告关闭按钮失败：{e}")
            time.sleep(1.5)
    print(f"{wait_sec}秒内未检测到广告弹窗或未能关闭")
    return False

@app.route("/ocr_check", methods=["POST"])
def ocr_check():
    target = request.json["text"]
    page_xml = d.dump_hierarchy()
    has_text = target in page_xml
    return jsonify({"code":0, "exist": has_text})

@app.route("/screenshot", methods=["GET"])
def screenshot():
    path = request.json.get("path", "./screen.png")
    d.screenshot(path)
    return jsonify({"code":0})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8766, debug=False)
# Yuu App UI 自动化测试

基于 `uiautomator2` + Flask 桥接服务的安卓 App UI 自动化测试脚本集，覆盖 Yuu SIT 应用的登录、退出、积分兑换、品牌外跳、送朋友（Gift to friend）等核心流程。

## 环境准备

```bash
# 1. 创建虚拟环境（macOS，uv 方式，与仓库历史一致）
uv venv .venv --python 3.13
uv pip install -r requirements.txt --python .venv/bin/python

# 2. 设备连接：USB 连接安卓真机并开启 USB 调试
adb devices        # 应能看到设备序列号

# 3. 敏感配置：.env（不入库，手动放置）
#    LR_API_KEY / LR_API_SECRET   LoginRadius 短信验证码接口凭证
```

## 运行方式

所有脚本按固定顺序配合使用，**必须先启动桥接服务**：

```bash
# 第一步：启动桥接服务（监听 8766 端口，保持运行）
.venv/bin/python android_bridge_server.py

# 第二步：按需运行各流程脚本
.venv/bin/python yuu_login.py          # 登录
.venv/bin/python yuu_logout.py         # 退出登录
.venv/bin/python yuu_redeem.py         # 积分兑换
.venv/bin/python yuu_shopnow.py        # 品牌外跳
.venv/bin/python yuu_gift.py           # 送朋友
```

---

## android_bridge_server.py — 设备桥接服务

其余所有脚本的前置依赖。Flask HTTP 服务封装 uiautomator2 操作，启动时自动连接第一个 ADB 设备（无设备则退出）。

| 接口 | 方法 | 说明 |
|---|---|---|
| `/open_app` | POST | 启动应用，`{"package": "com.dfg.anfield.sit"}` |
| `/click` | POST | 按文字/资源ID点击，未点中返回 `code:-1`（真实回报，不假成功） |
| `/input` | POST | 逐字符输入文字（防模拟器丢字） |
| `/input_otp_split` | POST | 定位验证码输入框，清空后逐位输入验证码 |
| `/hide_keyboard` | POST | 按返回键收起软键盘 |
| `/scroll` | POST | 页面滑动，`{"dir": "up/down/left/right"}` |
| `/ocr_check` | POST | 页面文本断言，`{"text": "My coupons"}` → `{"exist": true}` |
| `/screenshot` | GET | 截图保存，请求体带 `{"path": "..."}` |

**内含的 `close_fullscreen_ad(d, wait_sec, allow_coordinate_click)` 函数**（供各流程脚本 import）：
PTO 全屏广告关闭，四层定位按可靠性排序：`close_btn` resource-id（实测 PTO 广告专用）→ 多种叉号/跳过文字（× ✕ Skip 跳过…）→ content-desc → 右上角比例坐标（**默认关闭**，无广告时盲点会误触其他元素）。

## yuu_login.py — 登录

**前置**：桥接服务运行中；应用已安装；`.env` 含 LoginRadius 凭证。

**流程步骤**：
1. 启动应用 → 处理引导页/语言弹窗（`English - 英文` → `確定`）/ 系统权限弹窗
2. 点击登录入口（`Log in`/`登入`）→ 区号弹窗选 `+852` 再改 `+86` → 输入手机号
3. 点击获取验证码 → **统一等待循环**：同时观察 OTP 输入框与 reCAPTCHA（验证码组件可能延迟十几秒才弹）
4. reCAPTCHA 处理：自动勾选「我不是机器人」→ 若被风控转图片挑战，**提示人工完成**（最长等 180 秒），完成后自动继续
5. 调 LoginRadius 接口取真实验证码 → 逐位输入 → 点登录
6. 登录后处理：关 PTO 广告、语言/权限弹窗、回主页 → 断言「My coupons」

**输出**：控制台逐步日志 + 汇总报告；**已知行为**：reCAPTCHA 图片挑战必须人工完成（不破解，Google 风控持续变化）；脚本对繁中/英文界面均兼容。

## yuu_logout.py — 退出登录

**前置**：已登录（首页可见 My coupons）；未登录则直接跳过。

**流程步骤**：
1. 点击首页左上角 profile 图标（`imgHomeAccount`，坐标兜底 (84,397)）
2. Account 页 → 点右上角设置图标（`my_account_setting`）
3. 上划（最多 8 次）直到出现「Logout/Log out/登出」→ 点击
4. 校验回到登录前页面（出现 Sign up / Log in）

## yuu_redeem.py — 积分兑换（卡片类型策略表驱动）

**前置**：已登录。

```bash
.venv/bin/python yuu_redeem.py "CHOCO FUDGE" [品牌图标序号] [--dry]
# 参数1：目标卡片标题关键词（默认 CHOCO FUDGE PREMIUM CAKE）
# --dry：只完成导航与卡片识别分类，不实际点击兑换
```

**流程步骤**：
1. 自动恢复：熄屏唤醒/锁屏解锁/退到桌面重新拉起/卡死白页面冷重启/未登录明确报错
2. 上划到 Latest offers（标题 + 图标行完整可见才算到位）
3. 品牌图标行复位到起点（慢拖，图标 x 坐标不变 = 到边界）→ 点固定位置图标 → **CTA 横幅文字验证**（`at 7-Eleven`）
4. 滚动搜索目标卡片：**残缺层级（无卡片节点）重读不滑动**，防止滑过头来回找
5. 找到卡片 → 按 **CARD_TYPES 策略表**识别类型并执行对应流程
6. 验证：轮询成功 toast + 余额下降双重确认

**CARD_TYPES 策略表**（新增类型在表里加一项即可）：
| 类型 | 按钮文案 | 处理方式 |
|---|---|---|
| claimed | Claimed/已領取/已兌換 | 已领完，报告后跳过 |
| points_redeem_sheet | Redeem 2,000/兌換…（带数字） | 点卡片按钮 → 底部弹层 → 再点弹层确认 |
| redeem_now | Redeem now/立即兌換 | 无弹层，直接 toast/余额验证 |

**实测关键坑位**：
- 弹层首次打开有「Gift to friend」引导动画，**立即点击会被引导层吃掉**——先等引导播完再点确认
- 点 Confirm 后有点阵加载动画、弹窗暂不消失属正常处理中，**不能补点**（会重复兑换）
- 品牌选中后图标行自动滚动居中，位置不固定，必须先复位再按位置点
- `d.swipe(x1,y1,x2,y2)` 是"手指起点→终点"：手指向右慢拖才是回滚列表；快滑带惯性会滚过头
- 顶栏余额在弹层打开期间不刷新，余额验证需在弹层关闭后或冷重启后读

## yuu_shopnow.py — 品牌外跳（Shop Now）

**前置**：已登录；系统默认浏览器可用。

```bash
.venv/bin/python yuu_shopnow.py [品牌图标序号(0=mannings)] [--dry]
```

**流程步骤**：
1. Latest offers → 图标行复位 → 点击品牌图标（默认第 1 个 mannings），CTA 横幅验证
2. 点击 CTA 横幅本体（横幅标题文案不固定：`Shop now`/`Shop Now!`，所以点卡片坐标而非文字）
3. 弹窗「Leaving so soon?」→ 点击「Go to website」（繁中「前往網站」兼容）
4. 验证系统浏览器打开（前台包名 ≠ yuu）
5. `app_start` 切回 Yuu App → 点击**另一个**品牌 banner → PTO 广告弹出 → 点右上角 × 关闭并验证

## yuu_gift.py — 送朋友（Gift to friend）

**前置**：已登录；受赠手机号可接收短信通知。

```bash
.venv/bin/python yuu_gift.py [卡片标题关键词] [--dry]
# 默认目标：Testing Targeted Retail ticket，送 +86 18049779775，数量 2
```

**流程步骤**：
1. 选中 7-ELEVEN（同 redeem 的品牌选择逻辑）→ 滚动找到目标卡片 → 点卡片 Redeem 按钮
2. 弹层打开，**先等 3 秒**让引导动画播完
3. 拨动「Gift to friend」开关 → **必须点开关节点自身中心**（`giftToFriendSwitch` 自己是 clickable；点整个 LinearLayout 的几何中心会落在标签文字上不生效）
4. 点数量「+」加一（可按需改次数）
5. 区号选择器（`custom_input_spinner`）弹窗中选 `+86` → 手机号输入框（`giftPhoneNumberEditText`）输入号码 → 收起键盘
6. 点底部 Redeem 按钮（金额随数量变化，如 Redeem 1,000）
7. 「Confirm your gift」弹窗核对信息 → 点 **Confirm** → 有点阵加载动画、弹窗暂不消失属正常处理中，**不能因此补点**（会重复赠送）
8. 断言：密集采样成功文案（Reward redeemed/Gift sent/已兌換…），余额下降作辅助证据

---

## 通用已知问题与对策

| 现象 | 原因 | 对策（已内置） |
|---|---|---|
| dump 层级残缺（只有状态栏） | uiautomator 服务偶发抖动 | `safe_dump` 校验包名重试；残缺时不滑动只重读 |
| 设备熄屏锁屏导致脚本失败 | 闲置自动锁屏 | `svc power stayon true` + 唤醒/`dismiss-keyguard`/上滑解锁；有 PIN 锁需人工解锁一次 |
| 应用退到桌面 | 根页面按了返回键 | `bring_app_foreground` 自动拉起；确认兑换后的流程**不再按返回键** |
| 应用卡在异常白页面 | 上次会话残留 | 自动冷重启（force-stop + 重启）回默认主页 |
| 登录会话失效（约 2 小时） | SIT 服务端会话时长 | 脚本报「未登录状态」，先运行 `yuu_login.py` |
| reCAPTCHA 图片挑战 | Google 风控识别自动化 | 脚本自动勾选复选框；图片挑战人工完成。根治方案：SIT 环境换 Google 官方测试密钥 |

## 项目结构（三层架构）

```
AppUi/
├── core/                      # 基础设施层（与页面无关的通用能力）
│   ├── device.py              # u2连接、parse_nodes、safe_dump（残缺层级重试+熄屏唤醒）、拉起应用
│   └── navigator.py           # ensure_home_tab（含冷重启/未登录检测）、goto_latest_offers、关广告
├── pages/                     # 页面/模块层（控件id + 该页面的原子操作）
│   ├── home_page.py           # 品牌图标行（复位/遍历选择）、CTA横幅、offer卡片搜索、CARD_TYPES策略表
│   ├── redeem_sheet.py        # 兑换弹层：Gift开关、数量、区号、手机号、底部Redeem、引导等待
│   └── dialogs.py             # 外跳确认弹窗（Go to website）
├── yuu_login.py               # 业务流层：场景编排 + 断言（各脚本可独立运行，入口不变）
├── yuu_logout.py / yuu_redeem.py / yuu_shopnow.py / yuu_gift.py
└── config → 各脚本的常量区（目标卡片关键词、手机号、策略表参数等）
```

分工原则：**pages 层回答"页面有什么、能做什么"，业务流层回答"用例验证什么"，core 层回答"怎么和设备打交道"**。
新增兑换卡片类型只需在 `pages/home_page.py` 的 CARD_TYPES 表加一项；App 控件 id 改版只需改 pages 对应文件。

## 脚本依赖关系

```
android_bridge_server.py（桥接服务，独立进程常驻；yuu_login 走 HTTP 接口，其余脚本直接 import 其设备连接）
        │
        ├── core/device.py ── core/navigator.py
        │         │
        ├── pages/home_page.py ── pages/redeem_sheet.py ── pages/dialogs.py
        │         │
yuu_login.py（HTTP 桥接） │ yuu_redeem.py │ yuu_gift.py │ yuu_shopnow.py │ yuu_logout.py
get_yuu_otp.py（LoginRadius 短信验证码，被 yuu_login 调用）
env_loader.py（.env 加载，被验证码脚本使用）
```

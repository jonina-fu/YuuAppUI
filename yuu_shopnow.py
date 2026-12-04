"""YUU SIT 品牌外跳(Shop Now)与返回广告处理自动化

业务流入口：页面操作在 pages/，通用能力在 core/。
流程：
  1. 主页 → Latest offers → 图标行复位 → 点击品牌图标（默认第1个mannings）
  2. 点击品牌CTA横幅（Shop Now! at {brand}）
  3. 弹窗'Leaving so soon?' → 点击'Go to website' → 系统浏览器打开品牌主页
  4. 切回Yuu App → 切换到不同banner → PTO广告弹出 → 点击右上角×关闭

用法：python yuu_shopnow.py [品牌图标序号(0起)] [--dry]

已知控件id：
  home_banner_item_logo          品牌图标（纯图片，行复位后按序号定位）
  textView_banner_service_title/description  品牌CTA横幅（标题文案不固定，点卡片坐标）
  close_btn                      PTO全屏广告关闭按钮
注意：
  - CTA横幅的description是品牌归属的可靠标识（'at Mannings'/'at Shell'）
  - 从浏览器切回App后再切换banner，会触发PTO广告（close_btn关闭）
"""
import sys
import time

from core.device import d
from core.navigator import goto_latest_offers
from pages.dialogs import handle_leaving_dialog
from pages.home_page import (banner_text, click_brand_icon,
                             click_shop_now_banner, reset_brand_row_to_start,
                             visible_brand_icons)

BRAND_ICON_INDEX = 0        # 复位后第1个=mannings
SWITCH_ICON_INDEX = 2       # 返回后切换到的其他banner序号
DRY_RUN = "--dry" in sys.argv

YUU_PKG = "com.dfg.anfield.sit"


def select_brand(index):
    """点击起点处第index+1个品牌图标并读取CTA横幅，返回是否点击成功"""
    tgt = click_brand_icon(index)
    if tgt is None:
        return False
    print(f"CTA横幅：{banner_text()!r}")
    return True


def switch_back_and_handle_ad(switch_icon_index):
    """切回Yuu App → 点击其他品牌banner切换 → PTO广告出现 → 点右上角×关闭"""
    d.app_start(YUU_PKG)
    time.sleep(5)
    print("已切回Yuu App")
    icons = visible_brand_icons()
    if len(icons) <= switch_icon_index:
        print(f"❌ 可见图标数{len(icons)}不足")
        return False
    tgt = icons[switch_icon_index]
    d.click(x=tgt["cx"], y=tgt["cy"])
    print(f"已切换banner：点击第{switch_icon_index + 1}个图标({tgt['cx']},{tgt['cy']})")
    time.sleep(3.5)
    ad = d(resourceId="com.dfg.anfield.sit:id/close_btn")
    if not ad.exists(timeout=6):
        print("⚠️ 切换banner后PTO广告未弹出（该场景本次未触发），流程结束")
        return True
    ad.click()
    print("PTO广告已弹出，已点击右上角×关闭")
    time.sleep(1.5)
    closed = not d(resourceId="com.dfg.anfield.sit:id/close_btn").exists(timeout=2)
    print("✅ 广告已关闭" if closed else "⚠️ 广告关闭后close_btn仍可见")
    return closed


def shopnow_flow():
    print("============== YUU SIT 品牌外跳流程开始 ==============")
    print(f"目标品牌图标序号：{BRAND_ICON_INDEX}" + ("（DRY RUN）" if DRY_RUN else ""))

    if not goto_latest_offers():
        return False
    if not reset_brand_row_to_start():
        print("❌ 品牌图标行未能复位到起点")
        return False

    # 步骤1：选中目标品牌banner
    if not select_brand(BRAND_ICON_INDEX):
        return False

    if DRY_RUN:
        print("DRY RUN：跳过外跳点击")
        return True

    # 步骤2：点击Shop Now横幅 → 弹窗 → Go to website
    if not click_shop_now_banner():
        return False
    if not handle_leaving_dialog():
        return False

    # 步骤3：验证浏览器已打开
    time.sleep(3)
    cur = d.app_current().get("package", "")
    if YUU_PKG in cur:
        print("❌ 点击Go to website后仍停留在yuu应用")
        return False
    print(f"✅ 浏览器已打开（{cur}）")

    # 步骤4：切回Yuu App，切换banner触发PTO广告并关闭
    return switch_back_and_handle_ad(SWITCH_ICON_INDEX)


if __name__ == "__main__":
    ok = shopnow_flow()
    print("\n测试结论：", "✅ 外跳流程通过" if ok else "❌ 外跳流程失败")

"""系统级弹窗处理：外跳确认（Leaving so soon → Go to website）等。

实测要点（2026-12）：
  - 品牌CTA横幅点击后弹窗文案为 'Leaving so soon?'，
    按钮为 'Go to website' / 'Go back to yuu'（繁中：前往網站）
  - 点击 Go to website 后由系统浏览器接管（前台包名变为浏览器）
"""
import time

from core.device import d, safe_dump, parse_nodes

LEAVING_BUTTONS = ("Go to website", "前往網站", "前往网站")


def handle_leaving_dialog(patterns=None, timeout=8):
    """外跳确认弹窗：点击'Go to website'（双语兼容），返回是否点击成功"""
    patterns = patterns or LEAVING_BUTTONS
    deadline = time.time() + timeout
    while time.time() < deadline:
        xml = safe_dump()
        btns = [n for n in parse_nodes(xml)
                if any(p.lower() in n["text"].lower() for p in patterns)]
        if btns:
            b = btns[0]
            d.click(x=b["cx"], y=b["cy"])
            print(f"已点击Go to website({b['cx']},{b['cy']})")
            return True
        time.sleep(1)
    print("❌ 未找到Go to website按钮")
    return False

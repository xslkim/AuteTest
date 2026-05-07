#!/usr/bin/env python3
"""
纯视觉自动化计算器演示: 5 × 7 = 35

支持两种视觉 LLM 后端：
  1. Google Gemini（推荐，免费额度）
     - 获取免费 Key: https://aistudio.google.com/apikey
     - pip install google-genai
     - 运行: py calc_vision.py --backend gemini --key YOUR_KEY

  2. Ollama（本地，完全免费）
     - 安装: https://ollama.com/download
     - 下载模型: ollama pull llava  (或 moondream 更轻量)
     - 运行: py calc_vision.py --backend ollama --model llava
"""

import argparse
import subprocess
import time
import base64
import io
import re
import sys

import pyautogui
from PIL import ImageGrab

pyautogui.FAILSAFE = True   # 鼠标移到屏幕左上角可中止脚本
pyautogui.PAUSE = 0.2

# 操作序列: (要点击的按钮, 点击后显示屏期望出现的文字)
STEPS = [
    ("5",  "5"),
    ("×",  "×"),
    ("7",  "7"),
    ("=",  "35"),
]


# ─────────────────────────────────────────────────────────────
# 视觉 LLM 后端
# ─────────────────────────────────────────────────────────────

class GeminiBackend:
    def __init__(self, api_key: str, model: str = "gemini-2.0-flash"):
        from google import genai
        self.client = genai.Client(api_key=api_key)
        self.model = model
        print(f"  后端: Google Gemini ({model})")

    def ask(self, screenshot_b64: str, prompt: str) -> str:
        from google.genai import types
        image_bytes = base64.b64decode(screenshot_b64)
        response = self.client.models.generate_content(
            model=self.model,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type="image/png"),
                prompt,
            ],
        )
        return response.text.strip()


class OllamaBackend:
    def __init__(self, model: str = "llava"):
        import requests
        self.model = model
        self.requests = requests
        # 验证 Ollama 是否在运行
        try:
            r = requests.get("http://localhost:11434/api/tags", timeout=3)
            models = [m["name"] for m in r.json().get("models", [])]
            if not any(model in m for m in models):
                print(f"  警告: 模型 {model} 未找到，请先运行: ollama pull {model}")
        except Exception:
            print("  错误: Ollama 未运行，请先启动 Ollama")
            sys.exit(1)
        print(f"  后端: Ollama ({model})")

    def ask(self, screenshot_b64: str, prompt: str) -> str:
        response = self.requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": self.model,
                "prompt": prompt,
                "images": [screenshot_b64],
                "stream": False,
            },
            timeout=120,
        )
        return response.json()["response"].strip()


# ─────────────────────────────────────────────────────────────
# 工具函数
# ─────────────────────────────────────────────────────────────

def take_screenshot_b64() -> str:
    """全屏截图，返回 base64 编码的 PNG"""
    screenshot = ImageGrab.grab()
    buf = io.BytesIO()
    screenshot.save(buf, format="PNG")
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()


def parse_coords(text: str):
    """从文本中解析 x=NNN y=NNN"""
    x_m = re.search(r'x\s*=\s*(\d+)', text, re.IGNORECASE)
    y_m = re.search(r'y\s*=\s*(\d+)', text, re.IGNORECASE)
    if x_m and y_m:
        return int(x_m.group(1)), int(y_m.group(1))
    return None, None


def get_button_coords(backend, screenshot_b64: str, button_label: str) -> str:
    prompt = (
        f'这是 Windows 计算器的全屏截图。\n'
        f'请找到计算器中按钮 "{button_label}" 的中心点屏幕绝对像素坐标。\n'
        f'只返回坐标，格式严格为：x=数字 y=数字\n'
        f'例如：x=856 y=623\n'
        f'不要任何其他说明。'
    )
    return backend.ask(screenshot_b64, prompt)


def verify_display(backend, screenshot_b64: str, expected: str) -> tuple:
    prompt = (
        f'这是 Windows 计算器点击后的截图。\n'
        f'请查看计算器显示屏，判断当前内容是否包含 "{expected}"。\n'
        f'第一行必须是：OK 或 FAIL\n'
        f'第二行说明实际显示了什么。'
    )
    reply = backend.ask(screenshot_b64, prompt)
    ok = reply.upper().startswith("OK")
    return ok, reply


def read_final_result(backend, screenshot_b64: str) -> str:
    prompt = (
        '请读取 Windows 计算器显示屏上的数字结果。\n'
        '只返回数字，不要其他内容。'
    )
    return backend.ask(screenshot_b64, prompt)


# ─────────────────────────────────────────────────────────────
# 核心操作
# ─────────────────────────────────────────────────────────────

def click_button_with_retry(backend, button_label: str, expected_display: str, max_retries: int = 3) -> bool:
    for attempt in range(1, max_retries + 1):
        print(f"  [尝试 {attempt}/{max_retries}] 寻找按钮 [{button_label}]")

        shot = take_screenshot_b64()
        coord_reply = get_button_coords(backend, shot, button_label)
        print(f"    LLM 坐标回复: {coord_reply}")

        x, y = parse_coords(coord_reply)
        if x is None:
            print(f"    ✗ 无法解析坐标，重试...")
            time.sleep(1)
            continue

        print(f"    → 点击 ({x}, {y})")
        pyautogui.click(x, y)
        time.sleep(0.8)

        shot = take_screenshot_b64()
        ok, verify_reply = verify_display(backend, shot, expected_display)
        print(f"    验证: {verify_reply}")

        if ok:
            print(f"    ✓ 按钮 [{button_label}] 成功")
            return True
        else:
            print(f"    ✗ 显示不符预期，重新分析...")
            time.sleep(0.5)

    print(f"  ✗ 按钮 [{button_label}] 失败，超过最大重试次数")
    return False


# ─────────────────────────────────────────────────────────────
# 主流程
# ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="视觉自动化计算器 5×7=35")
    parser.add_argument("--backend", choices=["gemini", "ollama"], default="gemini",
                        help="视觉 LLM 后端（默认: gemini）")
    parser.add_argument("--key", default="",
                        help="Gemini API Key（或设置环境变量 GEMINI_API_KEY）")
    parser.add_argument("--model", default="",
                        help="模型名（Gemini 默认: gemini-2.0-flash，Ollama 默认: llava）")
    args = parser.parse_args()

    print("=" * 55)
    print("  视觉自动化计算器: 5 × 7 = 35")
    print("=" * 55)

    # 初始化后端
    if args.backend == "gemini":
        import os
        api_key = args.key or os.environ.get("GEMINI_API_KEY", "")
        if not api_key:
            print("\n错误: 请提供 Gemini API Key")
            print("  方式1: py calc_vision.py --backend gemini --key YOUR_KEY")
            print("  方式2: set GEMINI_API_KEY=YOUR_KEY")
            print("  获取免费 Key: https://aistudio.google.com/apikey")
            sys.exit(1)
        model = args.model or "gemini-2.0-flash"
        backend = GeminiBackend(api_key=api_key, model=model)
    else:
        model = args.model or "llava"
        backend = OllamaBackend(model=model)

    # Step 1: 启动计算器
    print("\n[Step 1] 启动 Windows 计算器...")
    subprocess.Popen("calc", shell=True)
    time.sleep(2.5)

    shot = take_screenshot_b64()
    confirm = backend.ask(shot, "截图中是否有 Windows 计算器窗口？回复 yes 或 no")
    print(f"  计算器检测: {confirm}")
    if "no" in confirm.lower():
        print("  未检测到计算器，再等待 2 秒...")
        time.sleep(2)

    # Step 2-5: 依次点击 5 → × → 7 → =
    for step_num, (button_label, expected) in enumerate(STEPS, start=2):
        print(f"\n[Step {step_num}] 点击 [{button_label}]，期望显示: {expected}")
        if not click_button_with_retry(backend, button_label, expected):
            print("\n自动化流程失败")
            sys.exit(1)
        time.sleep(0.3)

    # Step 6: 读取结果
    print("\n[Step 6] 读取最终结果...")
    time.sleep(0.5)
    shot = take_screenshot_b64()
    result = read_final_result(backend, shot)

    print("\n" + "=" * 55)
    print(f"  计算完成: 5 × 7 = {result}")
    print("=" * 55)
    if result.strip() == "35":
        print("  ✓ 结果正确！")
    else:
        print(f"  ✗ 结果异常，LLM 读取到: {result}")


if __name__ == "__main__":
    main()

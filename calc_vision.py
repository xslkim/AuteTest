#!/usr/bin/env python3
"""
纯视觉自动化计算器演示: 5 × 7 = 35
支持 Google Gemini 和 Ollama 两种后端。

运行:
    py calc_vision.py --backend ollama --model minicpm-v:latest --host http://10.11.0.123:28801
    py calc_vision.py --backend gemini --key YOUR_KEY
"""

import argparse
import subprocess
import time
import base64
import io
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import pyautogui
from PIL import ImageGrab

if sys.stdout.encoding and sys.stdout.encoding.lower() in ("gbk", "cp936", "cp1252"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.2

STEPS = [
    ("5", "5"),
    ("×", "×"),
    ("7", "7"),
    ("=", "35"),
]


# ─────────────────────────────────────────────────────────────
# Logger
# ─────────────────────────────────────────────────────────────

class Logger:
    """把所有关键信息写入带时间戳的日志目录"""

    def __init__(self):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.log_dir = Path("logs") / ts
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.log_dir / "run.log"
        self._call_index = 0
        self._t_start = time.time()
        self._write(f"=== 运行开始 {ts} ===\n")
        print(f"[日志目录] {self.log_dir.resolve()}")

    # ── 内部写入 ──────────────────────────────────────────────

    def _write(self, text: str):
        elapsed = time.time() - self._t_start
        prefix = f"[{elapsed:7.2f}s] "
        lines = text.splitlines(keepends=True)
        with self.log_file.open("a", encoding="utf-8") as f:
            for line in lines:
                f.write(prefix + line)
                prefix = " " * len(prefix)

    # ── 截图 ──────────────────────────────────────────────────

    def save_screenshot(self, b64: str, label: str) -> Path:
        """把 base64 PNG 保存为文件，返回路径"""
        name = f"{label.replace(' ', '_').replace('[', '').replace(']', '')}.png"
        path = self.log_dir / name
        path.write_bytes(base64.b64decode(b64))
        return path

    def log_screenshot(self, b64: str, label: str, width: int, height: int):
        raw_bytes = len(b64) * 3 // 4
        path = self.save_screenshot(b64, label)
        msg = (
            f"[截图] {label}\n"
            f"  尺寸: {width}×{height}px\n"
            f"  文件大小: {raw_bytes/1024:.1f} KB  |  base64长度: {len(b64)} chars\n"
            f"  保存至: {path.name}\n"
        )
        self._write(msg)
        print(f"  [截图] {width}×{height}px, {raw_bytes/1024:.1f} KB → {path.name}")

    # ── LLM 调用 ──────────────────────────────────────────────

    def log_llm_request(self, prompt: str, has_image: bool, image_b64_len: int = 0) -> int:
        self._call_index += 1
        idx = self._call_index
        payload_kb = image_b64_len * 3 // 4 // 1024 if has_image else 0
        msg = (
            f"[LLM #{idx} 请求]\n"
            f"  含图片: {'是' if has_image else '否'}"
            + (f"  图片payload: {payload_kb} KB" if has_image else "") + "\n"
            f"  Prompt:\n    {prompt.replace(chr(10), chr(10)+'    ')}\n"
        )
        self._write(msg)
        print(f"  [LLM #{idx}] 发送请求 | 含图片: {'是' if has_image else '否'}"
              + (f" ({payload_kb} KB)" if has_image else ""))
        return idx

    def log_llm_response(self, idx: int, response: str, elapsed: float,
                          extra: dict = None):
        msg = (
            f"[LLM #{idx} 响应] 耗时 {elapsed:.2f}s\n"
            f"  回复: {repr(response)}\n"
        )
        if extra:
            for k, v in extra.items():
                msg += f"  {k}: {v}\n"
        self._write(msg)
        print(f"  [LLM #{idx}] 响应 {elapsed:.2f}s | {repr(response[:120])}")

    def log_llm_error(self, idx: int, error: Exception, elapsed: float):
        msg = (
            f"[LLM #{idx} 错误] 耗时 {elapsed:.2f}s\n"
            f"  {type(error).__name__}: {error}\n"
        )
        self._write(msg)
        print(f"  [LLM #{idx}] 错误 {elapsed:.2f}s | {type(error).__name__}: {error}")

    # ── 通用日志 ──────────────────────────────────────────────

    def log(self, msg: str):
        self._write(msg + "\n")

    def section(self, title: str):
        line = f"\n{'─'*50}\n{title}\n{'─'*50}\n"
        self._write(line)
        print(f"\n{'─'*40}\n{title}\n{'─'*40}")

    def summary(self, results: list):
        self._write("\n=== 汇总 ===\n")
        for item in results:
            self._write(f"  {item}\n")
        self._write("=== 结束 ===\n")


# ─────────────────────────────────────────────────────────────
# 视觉 LLM 后端
# ─────────────────────────────────────────────────────────────

class GeminiBackend:
    def __init__(self, api_key: str, model: str, logger: Logger):
        from google import genai
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.logger = logger
        logger.log(f"[后端] Google Gemini ({model})")
        print(f"  后端: Google Gemini ({model})")

    def ask(self, screenshot_b64: str, prompt: str) -> str:
        from google.genai import types
        idx = self.logger.log_llm_request(prompt, has_image=True,
                                           image_b64_len=len(screenshot_b64))
        t0 = time.time()
        try:
            image_bytes = base64.b64decode(screenshot_b64)
            response = self.client.models.generate_content(
                model=self.model,
                contents=[
                    types.Part.from_bytes(data=image_bytes, mime_type="image/png"),
                    prompt,
                ],
            )
            text = response.text.strip()
            self.logger.log_llm_response(idx, text, time.time() - t0)
            return text
        except Exception as e:
            self.logger.log_llm_error(idx, e, time.time() - t0)
            raise


class OllamaBackend:
    def __init__(self, model: str, host: str, logger: Logger):
        import requests
        self.model = model
        self.host = host.rstrip("/")
        self.requests = requests
        self.logger = logger

        logger.log(f"[后端] Ollama ({model}) @ {self.host}")
        print(f"  后端: Ollama ({model}) @ {self.host}")

        # 连通性检查
        try:
            t0 = time.time()
            r = requests.get(f"{self.host}/api/tags", timeout=5)
            elapsed = time.time() - t0
            models = [m["name"] for m in r.json().get("models", [])]
            logger.log(f"[连通性] /api/tags 响应 {elapsed*1000:.0f}ms | 模型: {models}")
            print(f"  连通性: OK ({elapsed*1000:.0f}ms) | 可用模型: {models}")
            if not any(model in m for m in models):
                logger.log(f"[警告] 模型 {model} 未在列表中找到")
                print(f"  警告: 模型 {model} 未在列表中找到")
        except Exception as e:
            logger.log(f"[错误] 无法连接 Ollama: {e}")
            print(f"  错误: 无法连接 Ollama ({self.host}): {e}")
            sys.exit(1)

    def ask(self, screenshot_b64: str, prompt: str) -> str:
        idx = self.logger.log_llm_request(prompt, has_image=True,
                                           image_b64_len=len(screenshot_b64))
        payload = {
            "model": self.model,
            "prompt": prompt,
            "images": [screenshot_b64],
            "stream": False,
        }
        # 记录发送的 payload 大小（不把图片内容写进日志文件，太大了）
        payload_log = {k: (f"<base64 {len(v[0])} chars>" if k == "images" else v)
                       for k, v in payload.items()}
        self.logger.log(f"[HTTP POST] {self.host}/api/generate\n"
                        f"  payload (图片已省略): {json.dumps(payload_log, ensure_ascii=False)}")

        t0 = time.time()
        try:
            response = self.requests.post(
                f"{self.host}/api/generate",
                json=payload,
                timeout=300,
            )
            elapsed = time.time() - t0

            # 记录完整的原始响应
            raw = response.json()
            extra = {
                "HTTP状态": response.status_code,
                "prompt_eval_count": raw.get("prompt_eval_count"),
                "eval_count": raw.get("eval_count"),
                "prompt_eval_duration(ms)": raw.get("prompt_eval_duration", 0) // 1_000_000,
                "eval_duration(ms)": raw.get("eval_duration", 0) // 1_000_000,
                "total_duration(ms)": raw.get("total_duration", 0) // 1_000_000,
                "load_duration(ms)": raw.get("load_duration", 0) // 1_000_000,
            }
            text = raw.get("response", "").strip()
            self.logger.log_llm_response(idx, text, elapsed, extra)
            return text

        except Exception as e:
            elapsed = time.time() - t0
            self.logger.log_llm_error(idx, e, elapsed)
            raise


# ─────────────────────────────────────────────────────────────
# 截图工具
# ─────────────────────────────────────────────────────────────

def take_screenshot_b64(logger: Logger, label: str) -> str:
    """全屏截图，记录尺寸和大小，返回 base64 PNG"""
    t0 = time.time()
    screenshot = ImageGrab.grab()
    w, h = screenshot.size

    buf = io.BytesIO()
    screenshot.save(buf, format="PNG")
    buf.seek(0)
    raw = buf.read()
    b64 = base64.b64encode(raw).decode()

    elapsed = time.time() - t0
    logger.log(f"[截图耗时] {elapsed*1000:.0f}ms")
    logger.log_screenshot(b64, label, w, h)
    return b64


# ─────────────────────────────────────────────────────────────
# LLM 封装函数
# ─────────────────────────────────────────────────────────────

def get_button_coords(backend, screenshot_b64: str, button_label: str) -> str:
    prompt = (
        f'图片是一张 Windows 桌面截图，其中包含 Windows 计算器窗口。\n'
        f'请在图片中找到计算器按钮 "{button_label}"，并给出该按钮中心点的屏幕绝对像素坐标。\n'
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
    passed = reply.upper().startswith("OK")
    return passed, reply


def read_final_result(backend, screenshot_b64: str) -> str:
    prompt = (
        '请读取 Windows 计算器显示屏上的数字结果。\n'
        '只返回数字，不要其他内容。'
    )
    return backend.ask(screenshot_b64, prompt)


def parse_coords(text: str, logger: Logger):
    """解析 x=NNN y=NNN，同时记录解析结果"""
    x_m = re.search(r'x\s*=\s*(\d+)', text, re.IGNORECASE)
    y_m = re.search(r'y\s*=\s*(\d+)', text, re.IGNORECASE)
    if x_m and y_m:
        x, y = int(x_m.group(1)), int(y_m.group(1))
        logger.log(f"[坐标解析] 成功 → x={x}, y={y}")
        return x, y
    logger.log(f"[坐标解析] 失败 — 原文: {repr(text)}")
    return None, None


# ─────────────────────────────────────────────────────────────
# 核心操作
# ─────────────────────────────────────────────────────────────

def click_button_with_retry(backend, logger: Logger,
                             button_label: str, expected_display: str,
                             max_retries: int = 3) -> bool:
    for attempt in range(1, max_retries + 1):
        logger.section(f"按钮 [{button_label}] — 尝试 {attempt}/{max_retries}")

        # 截图 → 获取坐标
        shot = take_screenshot_b64(logger, f"btn_{button_label}_attempt{attempt}_before")
        try:
            coord_reply = get_button_coords(backend, shot, button_label)
        except Exception as e:
            logger.log(f"[错误] get_button_coords 异常: {e}")
            time.sleep(1)
            continue

        x, y = parse_coords(coord_reply, logger)
        if x is None:
            logger.log(f"[重试] 坐标解析失败，跳过本次")
            time.sleep(1)
            continue

        # 点击
        logger.log(f"[点击] pyautogui.click({x}, {y})")
        print(f"    → 点击 ({x}, {y})")
        pyautogui.click(x, y)
        time.sleep(0.8)

        # 截图 → 验证
        shot2 = take_screenshot_b64(logger, f"btn_{button_label}_attempt{attempt}_after")
        try:
            passed, verify_reply = verify_display(backend, shot2, expected_display)
        except Exception as e:
            logger.log(f"[错误] verify_display 异常: {e}")
            time.sleep(0.5)
            continue

        logger.log(f"[验证] 期望={repr(expected_display)} | 结果={'通过' if passed else '失败'} | 回复={repr(verify_reply)}")
        if passed:
            logger.log(f"[成功] 按钮 [{button_label}] 完成")
            return True

        logger.log(f"[重试] 验证不通过，重新分析")
        time.sleep(0.5)

    logger.log(f"[失败] 按钮 [{button_label}] 超过最大重试次数")
    return False


# ─────────────────────────────────────────────────────────────
# 主流程
# ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="视觉自动化计算器 5×7=35")
    parser.add_argument("--backend", choices=["gemini", "ollama"], default="gemini")
    parser.add_argument("--key",   default="", help="Gemini API Key")
    parser.add_argument("--model", default="", help="模型名")
    parser.add_argument("--host",  default="http://localhost:11434", help="Ollama 服务地址")
    args = parser.parse_args()

    logger = Logger()

    print("=" * 55)
    print("  视觉自动化计算器: 5 × 7 = 35")
    print("=" * 55)
    logger.log(f"参数: backend={args.backend} model={args.model} host={args.host}")

    # ── 初始化后端 ────────────────────────────────────────────
    if args.backend == "gemini":
        api_key = args.key or os.environ.get("GEMINI_API_KEY", "")
        if not api_key:
            print("\n错误: 请提供 Gemini API Key")
            sys.exit(1)
        model = args.model or "gemini-2.0-flash"
        backend = GeminiBackend(api_key=api_key, model=model, logger=logger)
    else:
        model = args.model or "llava"
        backend = OllamaBackend(model=model, host=args.host, logger=logger)

    summary_lines = []
    t_total = time.time()

    # ── Step 1: 启动计算器 ────────────────────────────────────
    logger.section("Step 1: 启动 Windows 计算器")
    subprocess.Popen("calc", shell=True)
    logger.log("[操作] 已执行 calc，等待 2.5s")
    time.sleep(2.5)

    shot = take_screenshot_b64(logger, "step1_calc_launched")
    try:
        confirm = backend.ask(shot, "这张图片是桌面截图，图中是否有 Windows 计算器窗口？只回复 yes 或 no")
        logger.log(f"[计算器检测] 回复: {repr(confirm)}")
        print(f"  计算器检测: {confirm}")
        if "no" in confirm.lower():
            logger.log("[警告] 未检测到计算器，追加等待 2s")
            print("  未检测到计算器，再等待 2 秒...")
            time.sleep(2)
    except Exception as e:
        logger.log(f"[错误] 计算器检测请求失败: {e}")
        print(f"  计算器检测失败: {e}")

    # ── Step 2-5: 依次点击 ───────────────────────────────────
    for step_num, (button_label, expected) in enumerate(STEPS, start=2):
        logger.section(f"Step {step_num}: 点击 [{button_label}]，期望显示={expected}")
        t_step = time.time()
        success = click_button_with_retry(backend, logger, button_label, expected)
        elapsed_step = time.time() - t_step
        result_str = "成功" if success else "失败"
        summary_lines.append(f"Step {step_num} 点击[{button_label}]: {result_str} ({elapsed_step:.1f}s)")
        if not success:
            logger.log("[流程终止] 自动化失败")
            print("\n自动化流程失败")
            logger.summary(summary_lines)
            sys.exit(1)
        time.sleep(0.3)

    # ── Step 6: 读取结果 ─────────────────────────────────────
    logger.section("Step 6: 读取最终结果")
    time.sleep(0.5)
    shot = take_screenshot_b64(logger, "step6_final_result")
    try:
        result = read_final_result(backend, shot)
        logger.log(f"[最终结果] LLM 回复: {repr(result)}")
    except Exception as e:
        logger.log(f"[错误] 读取结果失败: {e}")
        result = f"ERROR: {e}"

    total_elapsed = time.time() - t_total
    summary_lines.append(f"最终结果: {result} (期望: 35)")
    summary_lines.append(f"总耗时: {total_elapsed:.1f}s")

    print("\n" + "=" * 55)
    print(f"  计算完成: 5 × 7 = {result}")
    print("=" * 55)
    if result.strip() == "35":
        print("  ✓ 结果正确！")
        summary_lines.append("最终判断: 通过")
    else:
        print(f"  ✗ 结果异常，LLM 读取到: {result}")
        summary_lines.append("最终判断: 失败")

    logger.summary(summary_lines)
    print(f"\n[日志] 完整日志已保存至: {logger.log_dir.resolve()}")


if __name__ == "__main__":
    main()

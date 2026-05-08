#!/usr/bin/env python3
"""
Ollama 后端服务诊断脚本
用于排查视觉模型推理超时问题

用法:
    py test_ollama_backend.py
    py test_ollama_backend.py --host http://10.11.0.123:28801
    py test_ollama_backend.py --host http://10.11.0.123:28801 --image test.png
"""

import argparse
import base64
import io
import json
import sys
import time
import urllib.request
import urllib.error

DEFAULT_HOST  = "http://10.11.0.123:28801"
DEFAULT_MODEL = "minicpm-v:latest"
TIMEOUT_CONNECT = 5    # 秒，TCP 连接超时
TIMEOUT_INFER   = 300  # 秒，推理等待上限


# ──────────────────────────────────────────────
# 工具
# ──────────────────────────────────────────────

def ok(msg):  print(f"  [PASS] {msg}")
def fail(msg): print(f"  [FAIL] {msg}")
def info(msg): print(f"  [INFO] {msg}")


def http_get(url, timeout=TIMEOUT_CONNECT):
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode()


def http_post(url, payload: dict, timeout=TIMEOUT_INFER):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode())


def make_test_image_b64(size=(320, 240)) -> str:
    """生成一张纯色测试图（不依赖 Pillow）"""
    width, height = size
    # 最小 PNG 结构（纯红色）
    import struct, zlib

    def png_chunk(name, data):
        c = zlib.crc32(name + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", c)

    raw = b""
    for _ in range(height):
        raw += b"\x00"  # filter type: None
        for _ in range(width):
            raw += b"\xFF\x00\x00"  # RGB red

    png = (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + png_chunk(b"IDAT", zlib.compress(raw))
        + png_chunk(b"IEND", b"")
    )
    return base64.b64encode(png).decode()


def load_image_b64(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


# ──────────────────────────────────────────────
# 测试步骤
# ──────────────────────────────────────────────

def test_connectivity(host: str) -> bool:
    print("\n[Test 1] 基础连通性")
    url = f"{host}/"
    try:
        t0 = time.time()
        status, body = http_get(url)
        elapsed = time.time() - t0
        ok(f"HTTP {status} ({elapsed*1000:.0f} ms) — {body.strip()}")
        return True
    except Exception as e:
        fail(f"无法连接: {e}")
        return False


def test_list_models(host: str) -> list:
    print("\n[Test 2] 获取模型列表")
    url = f"{host}/api/tags"
    try:
        t0 = time.time()
        status, body = http_get(url)
        elapsed = time.time() - t0
        data = json.loads(body)
        models = [m["name"] for m in data.get("models", [])]
        ok(f"HTTP {status} ({elapsed*1000:.0f} ms)")
        for m in models:
            info(f"  模型: {m}")
        if not models:
            fail("未找到任何已加载模型")
        return models
    except Exception as e:
        fail(f"获取模型列表失败: {e}")
        return []


def test_text_inference(host: str, model: str) -> bool:
    print(f"\n[Test 3] 纯文本推理 (模型: {model})")
    url = f"{host}/api/generate"
    payload = {
        "model": model,
        "prompt": "Reply with the single word: OK",
        "stream": False,
    }
    try:
        info(f"发送纯文本请求，等待中（上限 {TIMEOUT_INFER}s）...")
        t0 = time.time()
        status, data = http_post(url, payload)
        elapsed = time.time() - t0
        reply = data.get("response", "").strip()
        ok(f"HTTP {status} | 耗时 {elapsed:.1f}s | 回复: {repr(reply)}")
        return True
    except TimeoutError:
        fail(f"推理超时（>{TIMEOUT_INFER}s）")
        return False
    except Exception as e:
        fail(f"请求失败: {e}")
        return False


def test_vision_inference(host: str, model: str, image_b64: str, label: str) -> bool:
    print(f"\n[Test 4] 视觉推理 (模型: {model}, 图片: {label})")
    url = f"{host}/api/generate"
    payload = {
        "model": model,
        "prompt": "这张图片的主要颜色是什么？只回复颜色名称。",
        "images": [image_b64],
        "stream": False,
    }
    size_kb = len(image_b64) * 3 // 4 // 1024
    info(f"图片大小约 {size_kb} KB（base64），等待中（上限 {TIMEOUT_INFER}s）...")
    try:
        t0 = time.time()
        status, data = http_post(url, payload)
        elapsed = time.time() - t0
        reply = data.get("response", "").strip()
        ok(f"HTTP {status} | 耗时 {elapsed:.1f}s | 回复: {repr(reply)}")
        info(f"prompt_eval_count={data.get('prompt_eval_count')}  "
             f"eval_count={data.get('eval_count')}  "
             f"eval_duration={data.get('eval_duration', 0) // 1_000_000}ms")
        return True
    except TimeoutError:
        elapsed = time.time() - t0
        fail(f"推理超时（{elapsed:.0f}s > {TIMEOUT_INFER}s）")
        return False
    except Exception as e:
        fail(f"请求失败: {e}")
        return False


# ──────────────────────────────────────────────
# 主流程
# ──────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Ollama 后端诊断脚本")
    parser.add_argument("--host",  default=DEFAULT_HOST,  help="Ollama 地址")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="模型名")
    parser.add_argument("--image", default="",            help="测试用图片路径（可选，不填则自动生成）")
    args = parser.parse_args()

    host  = args.host.rstrip("/")
    model = args.model

    print("=" * 60)
    print(f"  Ollama 后端诊断")
    print(f"  Host : {host}")
    print(f"  Model: {model}")
    print("=" * 60)

    results = {}

    # 1. 连通性
    results["connectivity"] = test_connectivity(host)
    if not results["connectivity"]:
        print("\n[ERROR] 无法连接服务器，后续测试跳过")
        sys.exit(1)

    # 2. 模型列表
    models = test_list_models(host)
    results["list_models"] = len(models) > 0
    if model not in " ".join(models):
        print(f"\n[WARN] 模型 {model} 不在列表中，后续推理测试可能失败")

    # 3. 纯文本推理
    results["text_inference"] = test_text_inference(host, model)

    # 4. 视觉推理
    if args.image:
        try:
            img_b64 = load_image_b64(args.image)
            label = args.image
        except Exception as e:
            fail(f"无法加载图片 {args.image}: {e}，改用自动生成图片")
            img_b64 = make_test_image_b64()
            label = "自动生成 320×240 红色测试图"
    else:
        img_b64 = make_test_image_b64()
        label = "自动生成 320×240 红色测试图"

    results["vision_inference"] = test_vision_inference(host, model, img_b64, label)

    # ── 汇总 ──
    print("\n" + "=" * 60)
    print("  诊断结果汇总")
    print("=" * 60)
    labels = {
        "connectivity":    "基础连通性",
        "list_models":     "获取模型列表",
        "text_inference":  "纯文本推理",
        "vision_inference":"视觉推理",
    }
    all_pass = True
    for key, label in labels.items():
        passed = results.get(key, False)
        status = "PASS" if passed else "FAIL"
        print(f"  [{status}] {label}")
        if not passed:
            all_pass = False

    print("=" * 60)
    if all_pass:
        print("  全部通过，服务状态正常")
    else:
        print("  存在失败项，请检查上方日志")
    print()


if __name__ == "__main__":
    main()

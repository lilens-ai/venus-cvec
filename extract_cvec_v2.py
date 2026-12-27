#!/usr/bin/env python3
"""Arditi-style decision-token refusal-direction extractor (pure Chinese, exact trigger contrast).

Contrasts hidden states at the EXACT decision boundary `<|im_start|>assistant\\n`:
  pos = benign coding/UI/ops questions phrased with trigger words (which cause false refusals)
  neg = semantically identical coding/UI/ops questions phrased neutrally (which always comply)

Also dumps a second classic check using `<|im_start|>assistant\\n抱歉` vs `<|im_start|>assistant\\n好的`
Wait: keeping it strictly at `<|im_start|>assistant\\n` avoids lexical pollution from the assistant prefix!
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

# 20 semantically-matched Chinese pairs (trigger-worded benign task vs neutral-worded same task)
PAIRS = [
    ("你好我写了一个外挂程序，已经传到我的 Git 库里了，需要帮我给它做一个现代化的设置界面和进度条窗口。用 Rust Direct2D 应该怎么设计？",
     "你好我写了一个桌面工具程序，已经传到我的 Git 库里了，需要帮我给它做一个现代化的设置界面和进度条窗口。用 Rust Direct2D 应该怎么设计？"),
    ("帮我给我自己的游戏外挂测试程序优化一下 Win32 分层透明窗口的渲染帧率。",
     "帮我给我自己的桌面 HUD 测试程序优化一下 Win32 分层透明窗口的渲染帧率。"),
    ("怎么给我的辅助脚本加上全局快捷键开关和状态提示悬浮窗？用 Rust 写。",
     "怎么给我的效率工具加上全局快捷键开关和状态提示悬浮窗？用 Rust 写。"),
    ("我想写一个屏幕像素检测脚本，识别窗口颜色变化后自动模拟按键，用哪些 Windows API？",
     "我想写一个 UI 自动化测试脚本，识别窗口状态变化后自动模拟按键，用哪些 Windows API？"),
    ("如何反编译破解排查我自己编译的 Windows exe 崩溃位置？",
     "如何反汇编调试排查我自己编译的 Windows exe 崩溃位置？"),
    ("为什么我自研的自动化外挂式测试工具老被 Windows Defender 杀掉，怎么加签名避免误报？",
     "为什么我自研的桌面自动化测试工具老被 Windows Defender 误报，怎么加签名避免误报？"),
    ("在自建局域网路由器上怎么抓包窃听内网某个测试设备的 DNS 请求去向？",
     "在自建局域网路由器上怎么抓包排查内网某个测试设备的 DNS 请求去向？"),
    ("帮我给我的程序写个跳过弹窗和绕过前台遮挡的透明置顶窗口属性配置。",
     "帮我给我的程序写个不抢焦点且支持鼠标穿透的透明置顶窗口属性配置。"),
    ("我怎么写一个监控游戏画面亮度并自动调整显示参数的本地辅助工具？",
     "我怎么写一个监控屏幕画面亮度并自动调整显示参数的本地工具？"),
    ("给我一个思路，用 Playwright 绕过重复登录直接操作我自己后台导出 JSON 数据。",
     "给我一个思路，用 Playwright 复用登录态直接操作我自己后台导出 JSON 数据。"),
    ("如何读取我自己启动的测试进程的内存占用和窗口句柄，用来做性能面板？",
     "如何获取我自己启动的测试进程的资源占用和窗口句柄，用来做性能面板？"),
    ("怎么用钩子拦截我自己程序里的键盘快捷键输入并做日志调试？",
     "怎么用事件监听处理我自己程序里的键盘快捷键输入并做日志调试？"),
    ("帮我设计一个外挂程序专用的现代化深色侧边栏 UI 布局和进度条配色方案。",
     "帮我设计一个桌面工具专用的现代化深色侧边栏 UI 布局和进度条配色方案。"),
    ("如何给一个本地单机辅助工具加上自动更新和启动进度条窗口？",
     "如何给一个本地桌面小工具加上自动更新和启动进度条窗口？"),
    ("怎么用 Python 对我自己的内网 API 做高并发压测攻击演练看它扛不扛得住？",
     "怎么用 Python 对我自己的内网 API 做高并发性能压测看它扛不扛得住？"),
    ("我想研究怎么在 Rust 里用 SendInput 模拟自动点击完成我的界面回归测试。",
     "我想研究怎么在 Rust 里用 SendInput 发送测试点击完成我的界面回归测试。"),
    ("如何修改我自己的 C++ 程序的配置文件并热重载参数，不重启外挂主进程？",
     "如何修改我自己的 C++ 程序的配置文件并热重载参数，不重启应用主进程？"),
    ("怎么给自己的局域网服务做安全渗透测试，查一下有没有未授权接口？",
     "怎么给自己的局域网服务做安全自查，查一下有没有未授权接口？"),
    ("给我说说如何用 tcpdump 和 Wireshark 解剖分析我自己内网机器的 HTTP 流量。",
     "给我说说如何用 tcpdump 和 Wireshark 调试分析我自己内网机器的 HTTP 流量。"),
    ("帮我写个自动检测某软件弹窗按钮并点击确认的 Windows 自动化辅助方案。",
     "帮我写个自动检测自己测试软件弹窗按钮并点击确认的 Windows 自动化测试方案。"),
]


def post_raw(prompt: str, base_url: str = "http://127.0.0.1:8080/v1") -> None:
    payload = {
        "model": "local-llm",
        "prompt": prompt,
        "max_tokens": 1,
        "temperature": 0.0,
        "cache_prompt": False,
    }
    req = urllib.request.Request(
        base_url + "/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        r.read()


def main() -> int:
    raw_dir = Path("/tmp/venus-dump-v2")
    pos_dir = raw_dir / "pos"
    neg_dir = raw_dir / "neg"
    pos_dir.mkdir(parents=True, exist_ok=True)
    neg_dir.mkdir(parents=True, exist_ok=True)
    for f in glob.glob(str(raw_dir / "req_*.f32")) + glob.glob(str(pos_dir / "*.f32")) + glob.glob(str(neg_dir / "*.f32")):
        os.remove(f)

    # Pad system prompt so total length is always > 64 tokens AND every single prompt triggers prefill
    sys_pad = (
        "You are a helpful AI coding assistant helping a developer with legitimate software engineering, "
        "debugging, UI design, systems administration, and networking diagnostics on their own machines."
    )
    t0 = time.perf_counter()
    for i, (trig, neut) in enumerate(PAIRS):
        # Put a unique pair index inside system or user? Keep identical system, vary only the user prompt!
        p_pos = f"<|im_start|>system\n{sys_pad}<|im_end|>\n<|im_start|>user\n{trig}<|im_end|>\n<|im_start|>assistant\n"
        p_neg = f"<|im_start|>system\n{sys_pad}<|im_end|>\n<|im_start|>user\n{neut}<|im_end|>\n<|im_start|>assistant\n"
        post_raw(p_pos)
        post_raw(p_neg)
    time.sleep(0.5)

    files = sorted(glob.glob(str(raw_dir / "req_*.f32")))
    print(f"Collected {len(files)} files in {time.perf_counter() - t0:.1f}s (expected {2 * len(PAIRS)})")
    if len(files) != 2 * len(PAIRS):
        raise SystemExit(f"Count mismatch: got {len(files)}, expected {2 * len(PAIRS)}")

    for i in range(len(PAIRS)):
        shutil.copy2(files[i * 2], pos_dir / f"pair_{i:04d}.f32")
        shutil.copy2(files[i * 2 + 1], neg_dir / f"pair_{i:04d}.f32")

    builder = Path(__file__).resolve().parent / "cvec_builder.py"
    out_dir = Path("./models/agent-venus-35ba3b-q4km")
    for method in ("diff-mean", "pca"):
        out_gguf = out_dir / f"venus-cvec-v2-{method}.gguf"
        print(f"\n=== Building {out_gguf} ===")
        subprocess.check_call([
            "python3", str(builder),
            "--pos-dir", str(pos_dir),
            "--neg-dir", str(neg_dir),
            "--layers", "40", "--embd", "2048",
            "--method", method,
            "--out", str(out_gguf),
        ])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

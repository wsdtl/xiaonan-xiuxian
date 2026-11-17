#!/usr/bin/env python3
"""独立绘图工具：调用火山方舟「豆包 Seedream 5.5」生成图片。

这个文件不 import game/launch，不参与项目包结构。
用法：
    python 绘图工具.py "国风仙侠，银发女修，冰蓝灵晶装饰"
    python 绘图工具.py "..." --style weapon
    python 绘图工具.py "..." --size 1024x1536 --output 立绘/xxx.png
    python 绘图工具.py "..." --token ark-xxx

密钥默认从环境变量 DOUBAO_ARK_API_KEY 读取（兼容 ARK_API_KEY），不要写进代码。
默认追加统一风格；要完全自己控制提示词时加 --style none。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_API = "https://ark.cn-beijing.volces.com/api/v3/images/generations"
DEFAULT_MODEL = "doubao-seedream-5-5-261028"
STYLE_SUFFIXES = {
    "character": (
        "国风仙侠人物立绘，半写实游戏CG，华丽层叠的服饰与轻甲，"
        "精雕纹样、晶石金属玉饰镶嵌、飘带与流苏，细节密度高，"
        "主材质与主色随角色设定变化，电影级光影，精致细节"
    ),
    "weapon": (
        "国风仙侠兵器立绘，半写实游戏CG，华丽器形与精细纹路，"
        "晶石金属玉饰镶嵌，层叠装饰与局部镂空，主材质与主色随武器设定变化，"
        "纯净背景，电影级光影，精致细节"
    ),
}
SIZES = {"1024x1024", "1024x1536", "1536x1024", "2048x2048", "2048x3072", "3072x2048", "512x512"}


def _token(cli: str | None) -> str:
    value = (
        cli
        or os.environ.get("DOUBAO_ARK_API_KEY", "")
        or os.environ.get("ARK_API_KEY", "")
    ).strip()
    if not value:
        raise SystemExit(
            "缺少 token：设置环境变量 DOUBAO_ARK_API_KEY，或传 --token。"
        )
    return value


def _payload(prompt: str, model: str, size: str) -> dict:
    return {
        "model": model,
        "prompt": prompt,
        "size": size,
        "response_format": "url",
        "watermark": False,
    }


def _request(payload: dict, token: str, api: str) -> dict:
    request = urllib.request.Request(
        api,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.loads(response.read().decode("utf-8", "replace"))


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=180) as response:
        return response.read()


def main() -> int:
    parser = argparse.ArgumentParser(description="火山方舟 豆包 Seedream 绘图工具")
    parser.add_argument("prompt", help="绘图提示词")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="模型名")
    parser.add_argument("--size", default="1024x1024", help="尺寸，如 1024x1536")
    parser.add_argument(
        "--style",
        choices=("character", "weapon", "none"),
        default="character",
        help="追加统一美术风格；none 表示只用自己的提示词",
    )
    parser.add_argument("--output", type=Path, help="输出图片路径")
    parser.add_argument("--api", default=DEFAULT_API, help="接口地址")
    parser.add_argument("--token", help="Bearer token；默认读 DOUBAO_ARK_API_KEY")
    args = parser.parse_args()

    token = _token(args.token)
    if args.size not in SIZES:
        print(f"警告：{args.size} 不在已知尺寸列表里，仍然提交", file=sys.stderr)
    prompt = args.prompt.strip()
    if args.style != "none":
        prompt = f"{prompt}。{STYLE_SUFFIXES[args.style]}"

    try:
        data = _request(_payload(prompt, args.model, args.size), token, args.api)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        print(f"HTTP {exc.code}: {body[:800]}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"请求失败：{exc}", file=sys.stderr)
        return 1

    items = data.get("data") or []
    if not items:
        print("接口没有返回图片。", file=sys.stderr)
        print(json.dumps(data, ensure_ascii=False)[:1000], file=sys.stderr)
        return 1

    output = args.output
    if output is None:
        output_dir = Path("绘图输出")
        output_dir.mkdir(parents=True, exist_ok=True)
        output = output_dir / (
            "image-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S") + ".png"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    for index, item in enumerate(items, start=1):
        url = item.get("url")
        if not url:
            continue
        target = output if index == 1 else output.with_name(
            f"{output.stem}-{index}{output.suffix}"
        )
        target.write_bytes(_download(url))
        print(f"已保存：{target}")
    usage = data.get("usage")
    if usage:
        print(f"用量：{json.dumps(usage, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
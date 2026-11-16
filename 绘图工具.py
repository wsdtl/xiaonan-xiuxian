#!/usr/bin/env python3
"""独立绘图工具：调用茶蘼 GPTimage 接口生成图片。

这个文件不 import game/launch，不参与项目包结构。
用法：
    python 绘图工具.py "国风仙侠，银发女修，冰蓝灵晶装饰"
    python 绘图工具.py "..." --reference 参考图.png
    python 绘图工具.py "..." --style weapon
    python 绘图工具.py "..." --token sk-xxx
Token 默认从环境变量 CHAMI_IMAGE_API_KEY 读取，不要写进代码。
默认追加统一风格；要完全自己控制提示词时加 --style none。
"""
from __future__ import annotations

import argparse
import base64
import datetime as _dt
import json
import mimetypes
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_API = "http://chami.yyqzx.com/GPTimage/chami/v1/chat/completions"
DEFAULT_MODEL = "gpt-image-2"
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
IMAGE_RE = re.compile(r"data:image/(png|jpeg|jpg|webp);base64,([A-Za-z0-9+/=\s]+)")
URL_RE = re.compile(r"https?://[^\s)\"']+\.(?:png|jpe?g|webp)(?:\?[^\s)\"']*)?")


def _token(cli: str | None) -> str:
    value = (cli or os.environ.get("CHAMI_IMAGE_API_KEY", "")).strip()
    if not value:
        raise SystemExit(
            "缺少 token：设置环境变量 CHAMI_IMAGE_API_KEY，或传 --token。"
        )
    return value


def _data_url(path: Path) -> str:
    mime, _ = mimetypes.guess_type(path.name)
    if not mime or not mime.startswith("image/"):
        raise SystemExit(f"参考图不是图片：{path}")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _messages(prompt: str, reference: Path | None) -> list[dict]:
    if reference is None:
        return [{"role": "user", "content": prompt}]
    return [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    "image_url": {"url": _data_url(reference)},
                },
            ],
        }
    ]


def _events(raw: str):
    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            yield json.loads(payload)
        except json.JSONDecodeError:
            continue


def _collect(obj, texts: list[str]) -> None:
    if isinstance(obj, str):
        texts.append(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            _collect(value, texts)
    elif isinstance(obj, list):
        for value in obj:
            _collect(value, texts)


def _save_images(raw: str, output: Path | None) -> list[Path]:
    texts: list[str] = []
    for event in _events(raw):
        _collect(event, texts)
    joined = "\n".join(texts)
    output_dir = output.parent if output else Path("绘图输出")
    output_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    for index, match in enumerate(IMAGE_RE.finditer(joined), start=1):
        extension = "jpg" if match.group(1) in {"jpeg", "jpg"} else match.group(1)
        payload = re.sub(r"\s+", "", match.group(2))
        try:
            data = base64.b64decode(payload, validate=True)
        except Exception:
            continue
        target = output or output_dir / (
            "image-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            + (f"-{index}" if index > 1 else "")
            + f".{extension}"
        )
        target.write_bytes(data)
        saved.append(target)
    if saved:
        return saved
    # 少数接口返回图片 URL 而不是 base64。
    for match in URL_RE.finditer(joined):
        url = match.group(0)
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                data = response.read()
        except Exception:
            continue
        target = output or output_dir / (
            "image-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            + f"-{len(saved) + 1}.png"
        )
        target.write_bytes(data)
        saved.append(target)
    return saved


def main() -> int:
    parser = argparse.ArgumentParser(description="茶蘼 GPTimage 独立绘图工具")
    parser.add_argument("prompt", help="绘图提示词")
    parser.add_argument(
        "--reference", type=Path, help="风格参考图（实验性；当前接口参数尚未跑通）"
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="模型名")
    parser.add_argument("--size", default="1024x1024", help="尺寸，如 1024x1024")
    parser.add_argument(
        "--style",
        choices=("character", "weapon", "none"),
        default="character",
        help="追加统一美术风格；none 表示只用自己的提示词",
    )
    parser.add_argument("--output", type=Path, help="输出图片路径")
    parser.add_argument("--api", default=DEFAULT_API, help="接口地址")
    parser.add_argument("--token", help="Bearer token；默认读 CHAMI_IMAGE_API_KEY")
    args = parser.parse_args()

    token = _token(args.token)
    prompt = args.prompt.strip()
    if args.style != "none":
        prompt = f"{prompt}。{STYLE_SUFFIXES[args.style]}"
    payload = {
        "model": args.model,
        "messages": _messages(prompt, args.reference),
        "n": 1,
        "size": args.size,
    }
    request = urllib.request.Request(
        args.api,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        print(f"HTTP {exc.code}: {body[:1000]}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"请求失败：{exc}", file=sys.stderr)
        return 1

    balance = None
    for event in _events(raw):
        if "GPTimage_balance" in event:
            balance = event["GPTimage_balance"]
    if balance is not None:
        print(f"余额：{balance}")
    saved = _save_images(raw, args.output)
    if not saved:
        print("接口返回里没有找到图片。", file=sys.stderr)
        print(raw[:2000], file=sys.stderr)
        return 1
    for path in saved:
        print(f"已保存：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

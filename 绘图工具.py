#!/usr/bin/env python3
"""独立绘图工具：默认走茶蘼绘图站（GPT Image），失败回退火山方舟豆包。

这个文件不 import game/launch，不参与项目包结构。
用法：
    python 绘图工具.py "国风仙侠，银发女修"
    python 绘图工具.py "..." --style weapon --output 立绘/x.png   # 默认 1536x1024
    python 绘图工具.py "..." --provider doubao
    python 绘图工具.py "..." --ref 参考图.png          # 图生图
    python 绘图工具.py "..." --chami-token xxx --token ark-xxx

密钥从环境变量读取，不要写进代码：
    CHAMI_API_KEY       茶蘼站 key
    DOUBAO_ARK_API_KEY  火山方舟 key（兼容 ARK_API_KEY）
"""
from __future__ import annotations

import argparse
import base64
import datetime as _dt
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

CHAMI_API = "http://chami.yyqzx.com/GPTimage/chami/v1/chat/completions"
CHAMI_MODEL = "gpt-image-2"
CHAMI_I2I_MODEL = "gpt-image-2(支持图生图)"
DOUBAO_API = "https://ark.cn-beijing.volces.com/api/v3/images/generations"
DOUBAO_MODEL = "doubao-seedream-5-5-261028"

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


def _chami_token(cli: str | None) -> str:
    value = (cli or os.environ.get("CHAMI_API_KEY", "")).strip()
    return value


def _doubao_token(cli: str | None) -> str:
    return (cli or os.environ.get("DOUBAO_ARK_API_KEY", "") or os.environ.get("ARK_API_KEY", "")).strip()


def _chami_generate(prompt: str, size: str, token: str, ref: bytes | None = None) -> bytes:
    payload = {
        "model": CHAMI_I2I_MODEL if ref else CHAMI_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "size": size,
    }
    if ref:
        payload["prompt"] = prompt
        payload["image_url"] = "data:image/png;base64," + base64.b64encode(ref).decode()
    request = urllib.request.Request(
        CHAMI_API,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        body = response.read().decode("utf-8", "replace")
    match = re.search(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)", body)
    if not match:
        message = "茶蘼站没有返回图片"
        err = re.search(r'"message":\s*"([^"]+)"', body)
        if err:
            message += f"：{err.group(1)}"
        raise RuntimeError(message)
    return base64.b64decode(match.group(2))


def _doubao_generate(prompt: str, size: str, token: str, ref: bytes | None = None) -> bytes:
    payload = {
        "model": DOUBAO_MODEL,
        "prompt": prompt,
        "size": size,
        "response_format": "url",
        "watermark": False,
    }
    if ref:
        payload["image"] = "data:image/png;base64," + base64.b64encode(ref).decode()
    request = urllib.request.Request(
        DOUBAO_API,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        data = json.loads(response.read().decode("utf-8", "replace"))
    url = data["data"][0]["url"]
    with urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=180
    ) as response:
        return response.read()


def _write(path: Path, blob: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="绘图工具（茶蘼 GPT Image 优先，豆包回退）")
    parser.add_argument("prompt")
    parser.add_argument("--style", choices=("character", "weapon", "none"), default="none")
    parser.add_argument("--size", default="1536x1024")
    parser.add_argument("--output", default="")
    parser.add_argument("--provider", choices=("auto", "chami", "doubao"), default="auto")
    parser.add_argument("--ref", default="", help="参考图路径（图生图）")
    parser.add_argument("--token", default="", help="豆包 token")
    parser.add_argument("--chami-token", default="", help="茶蘼 token")
    args = parser.parse_args(argv)

    prompt = args.prompt
    if args.style != "none":
        prompt = f"{prompt}。{STYLE_SUFFIXES[args.style]}"

    ref_bytes = None
    if args.ref:
        ref_path = Path(args.ref)
        if not ref_path.exists():
            raise SystemExit(f"参考图不存在：{ref_path}")
        data = ref_path.read_bytes()
        if ref_path.suffix.lower() == ".webp":
            from PIL import Image

            buffer = io.BytesIO()
            Image.open(io.BytesIO(data)).convert("RGB").save(buffer, "PNG")
            data = buffer.getvalue()
        ref_bytes = data

    output = Path(args.output) if args.output else (
        Path("绘图输出") / f"{_dt.datetime.now():%Y%m%d-%H%M%S}.png"
    )

    providers = [args.provider] if args.provider != "auto" else ["chami", "doubao"]
    errors: list[str] = []
    for provider in providers:
        try:
            if provider == "chami":
                token = _chami_token(args.chami_token)
                if not token:
                    raise RuntimeError("缺少 CHAMI_API_KEY")
                blob = _chami_generate(prompt, args.size, token, ref_bytes)
            else:
                token = _doubao_token(args.token)
                if not token:
                    raise RuntimeError("缺少 DOUBAO_ARK_API_KEY")
                blob = _doubao_generate(prompt, args.size, token, ref_bytes)
            saved = _write(output, blob)
            print(f"已保存：{saved}（{provider}）")
            return 0
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{provider}: {type(exc).__name__} {exc}")
            if args.provider != "auto":
                continue
    print("生成失败：\n" + "\n".join(errors), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
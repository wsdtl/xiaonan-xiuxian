from __future__ import annotations

import argparse
import asyncio
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import harness

BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
FENCE = chr(96) * 3


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", required=True)
    parser.add_argument("--name", default="测试角色")
    parser.add_argument("--command", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    services = await harness.build()
    await harness.ensure_character(services, args.user, args.name)
    result = await harness.run(args.user, args.command)
    lines = [f"# {args.out.removesuffix('.md')}", "", f"玩家：{args.user}　命令：{args.command}", "", FENCE + "text"]
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
        for action in getattr(reply.message, "actions", ()):
            lines.append("按钮：" + action.label)
    lines += [FENCE, ""]
    path = BASE / (args.out if args.out.endswith(".md") else args.out + ".md")
    path.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", path)


if __name__ == "__main__":
    asyncio.run(main())

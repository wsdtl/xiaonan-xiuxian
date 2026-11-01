import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import harness

BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "18-道侣.md"
FENCE = chr(96) * 3

async def main():
    services = await harness.build()
    await harness.ensure_character(services, "1684193123", "邓晓楠")
    result = await harness.run("1684193123", "道侣")
    lines = ["# 道侣入口", "", "玩家：1684193123　命令：道侣", "", FENCE + "text"]
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
        for action in getattr(reply.message, "actions", ()):
            lines.append("按钮：" + action.label)
    lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

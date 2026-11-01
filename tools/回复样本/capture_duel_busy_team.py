import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "duel-team-busy-snippet.md"
FENCE = chr(96) * 3

async def main():
    services = await harness.build()
    for uid, name in (("P:切甲", "切甲"), ("P:切乙", "切乙")):
        await harness.ensure_character(services, uid, name)
    await harness.run("P:切甲", "切磋 返工丁")
    result = await harness.run("P:切乙", "切磋 返工丙")
    lines = ["## 16. 目标已有待处理", "", "玩家：P:切乙　命令：切磋 返工丙", "", FENCE + "text"]
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
    lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "duel-busy-snippet.md"
FENCE = chr(96) * 3

async def main():
    services = await harness.build()
    for uid, name in (("P:返工切甲", "返工切甲"), ("P:返工切乙", "返工切乙"), ("P:返工切丙", "返工切丙")):
        await harness.ensure_character(services, uid, name)
    await harness.run("P:返工切甲", "切磋 返工切乙")
    result = await harness.run("P:返工切丙", "切磋 返工切乙")
    lines = ["## 15. 目标已有待处理", "", "玩家：P:返工切丙　命令：切磋 返工切乙", "", FENCE + "text"]
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
    lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

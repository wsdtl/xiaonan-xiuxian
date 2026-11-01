import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "sect-limit-snippet.md"
FENCE = chr(96) * 3

async def main():
    services = await harness.build()
    # 15 名普通成员 + 宗主，凑到 16 人，超过宗门战 15 人上限
    for i in range(1, 17):
        uid = f"P:宗门员{i}"
        await harness.ensure_character(services, uid, f"宗门员{i}")
        try:
            await services.core.sect.invite("P:返工甲", uid, f"上限邀{i}")
            await services.core.sect.accept(uid, f"上限接{i}")
            await services.core.sect.join_follow(uid, f"上限同行{i}")
        except Exception as exc:
            print("JOIN", i, type(exc).__name__, exc)
    challenge = await harness.run("P:返工甲", "宗门战 对手宗 10")
    accept = await harness.run("P:返工乙", "宗门战 接受")
    lines = ["## 23. 参战人数上限", "", "玩家：P:返工乙　命令：宗门战 接受", "", FENCE + "text"]
    for result in (challenge, accept):
        for reply in result.replies:
            lines.append(str(getattr(reply.message, "content", reply.message)))
    lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

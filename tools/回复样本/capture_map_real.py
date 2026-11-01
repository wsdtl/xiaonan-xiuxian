import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "17-地图.md"
FENCE = chr(96) * 3


def render(result):
    lines = []
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
        for action in getattr(reply.message, "actions", ()):
            lines.append("按钮：" + action.label)
    return "\n".join(lines)


async def main():
    services = await harness.build()
    cases = (
        ("地图总览", "P:返工炼", "地图"),
        ("州域详情", "P:返工炼", "地图 青岚州"),
        ("州域不存在", "P:返工炼", "地图 不存在"),
    )
    lines = ["# 地图分支（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(cases, start=1):
        result = await harness.run(uid, raw)
        if len(result.replies) != 1:
            raise AssertionError(f"{raw} 返回 {len(result.replies)} 条回执")
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

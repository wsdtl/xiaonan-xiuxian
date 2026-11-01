import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "10-纳戒.md"
FENCE = chr(96) * 3


def render(result):
    lines = []
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
        actions = getattr(reply.message, "actions", ())
        if actions:
            lines.append("按钮：" + "、".join(action.label for action in actions))
    return "\n".join(lines)


async def main():
    services = await harness.build()
    cases = (
        ("分类总览", "P:返工药", "纳戒"),
        ("真意清单", "P:返工药", "纳戒 真意"),
        ("真意单页越界", "P:返工药", "纳戒 真意 2"),
        ("恢复丹清单", "P:返工药", "纳戒 恢复丹"),
        ("空分类", "P:返工药", "纳戒 战丹"),
        ("分类不存在", "P:返工药", "纳戒 不存在"),
    )
    lines = ["# 纳戒分支（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(cases, start=1):
        result = await harness.run(uid, raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

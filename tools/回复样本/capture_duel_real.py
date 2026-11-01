import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from message.renderers.markdown import render_markdown

OUT = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本" / "03-切磋.md"
FENCE = chr(96) * 3


def render(result):
    lines = []
    for reply in result.replies:
        if hasattr(reply.message, "document"):
            lines.append(render_markdown(reply.message.document))
        else:
            lines.append(str(getattr(reply.message, "content", reply.message)))
        actions = getattr(reply.message, "actions", ())
        if actions:
            lines.append("按钮：" + "、".join(action.label for action in actions))
    return "\n".join(lines)


async def main():
    services = await harness.build()
    for uid, name in (("P:返工切甲", "返工切甲"), ("P:返工切乙", "返工切乙")):
        await harness.ensure_character(services, uid, name)
    steps = [
        ("目标不存在", "P:返工切甲", "切磋 不存在的人"),
        ("挑战自己", "P:返工切甲", "切磋 返工切甲"),
        ("发起切磋", "P:返工切甲", "切磋 返工切乙"),
        ("重复发起", "P:返工切甲", "切磋 返工切乙"),
        ("撤回切磋", "P:返工切甲", "切磋 撤回"),
        ("再次发起", "P:返工切甲", "切磋 返工切乙"),
        ("接受切磋", "P:返工切乙", "切磋 接受"),
        ("无待处理接受", "P:返工切乙", "切磋 接受"),
        ("再次发起后拒绝", "P:返工切甲", "切磋 返工切乙"),
        ("拒绝切磋", "P:返工切乙", "切磋 拒绝"),
        ("无待处理拒绝", "P:返工切乙", "切磋 拒绝"),
        ("挑战队员", "P:返工切甲", "切磋 返工丁"),
        ("队员接受带整队", "P:返工丁", "切磋 接受"),
    ]
    lines = ["# 切磋分支（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(steps, start=1):
        result = await harness.run(uid, raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

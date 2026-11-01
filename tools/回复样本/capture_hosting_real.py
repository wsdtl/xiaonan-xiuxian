import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "13-托管.md"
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
    await harness.ensure_character(services, "P:返工托3", "返工托3")
    cases = (
        ("未托管", "P:返工托3", "托管"),
        ("开始托管", "P:返工托3", "托管 探险 闭关"),
        ("重复开始托管", "P:返工托3", "托管 探险 闭关"),
        ("托管中", "P:返工托3", "托管"),
        ("继续托管失败", "P:返工托3", "继续托管"),
        ("取消托管", "P:返工托3", "取消托管"),
        ("再次取消", "P:返工托3", "取消托管"),
        ("取消后查看", "P:返工托3", "托管"),
        ("未知活动", "P:返工托3", "托管 不存在"),
        ("队伍托管开始", "P:返工丙", "托管 探险"),
        ("队伍托管中", "P:返工丙", "托管"),
        ("队伍取消托管", "P:返工丙", "取消托管"),
        ("宗门托管开始", "P:返工甲", "托管 探险"),
        ("宗门托管中", "P:返工甲", "托管"),
        ("宗门取消托管", "P:返工甲", "取消托管"),
    )
    lines = ["# 托管分支（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(cases, start=1):
        result = await harness.run(uid, raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "14-炼丹.md"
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
    await harness.ensure_character(services, "P:返工炼", "返工炼")
    cases = (
        ("炼丹总览", "P:返工炼", "炼丹"),
        ("目录分类·恢复丹", "P:返工炼", "炼丹目录 恢复丹"),
        ("目录分类·战丹", "P:返工炼", "炼丹目录 战丹"),
        ("目录分类·突破丹", "P:返工炼", "炼丹目录 突破丹"),
        ("目录分类·特殊丹", "P:返工炼", "炼丹目录 特殊丹"),
        ("目录详情", "P:返工炼", "炼丹目录 黄品清心散"),
        ("目录翻页", "P:返工炼", "炼丹目录 战丹 2"),
        ("目录末页", "P:返工炼", "炼丹目录 战丹 99"),
        ("丹药目录条目", "P:返工炼", "炼丹目录 恢复丹 1"),
        ("选择品级", "P:返工炼", "炼丹 清心散"),
        ("成丹", "P:返工炼", "炼丹 黄品清心散"),
        ("批量缺材", "P:返工炼", "炼丹 黄品清心散 2"),
        ("天品缺材", "P:返工炼", "炼丹 天品清心散"),
        ("丹药不存在", "P:返工炼", "炼丹 不存在"),
    )
    lines = ["# 炼丹分支（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(cases, start=1):
        result = await harness.run(uid, raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

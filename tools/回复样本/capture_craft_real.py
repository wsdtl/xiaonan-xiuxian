import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
FENCE = chr(96) * 3


def render(result):
    lines = []
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
        for action in getattr(reply.message, "actions", ()):
            lines.append("按钮：" + action.label)
    return "\n".join(lines)


async def capture(name, title, cases):
    lines = ["# " + title + "（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(cases, start=1):
        result = await harness.run(uid, raw)
        if len(result.replies) != 1:
            raise AssertionError(f"{raw} 返回 {len(result.replies)} 条回执")
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    path = BASE / name
    path.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", path)


async def main():
    services = await harness.build()
    await harness.ensure_character(services, "P:返工炼", "返工炼")
    await harness.ensure_character(services, "P:返工药", "返工药")
    await capture("15-炼器.md", "炼器分支", (
        ("炼器总览", "P:返工炼", "炼器"),
        ("器律目录", "P:返工炼", "炼器目录 法器"),
        ("器律详情", "P:返工炼", "炼器目录 无归劫锋"),
        ("器律不存在", "P:返工炼", "炼器目录 不存在"),
        ("器律缺材", "P:返工药", "炼器 无归劫锋"),
        ("成器", "P:返工炼", "炼器 无归劫锋"),
    ))
    await capture("16-炼阵.md", "炼阵分支", (
        ("炼阵总览", "P:返工炼", "炼阵"),
        ("阵法目录", "P:返工炼", "炼阵目录 2"),
        ("阵法目录末页", "P:返工炼", "炼阵目录 4"),
        ("阵法详情", "P:返工炼", "炼阵目录 黄品叠翠盘根阵"),
        ("阵法不存在", "P:返工炼", "炼阵目录 不存在"),
        ("阵法缺材", "P:返工药", "炼阵 黄品叠翠盘根阵"),
        ("选择品级", "P:返工炼", "炼阵 叠翠盘根阵"),
        ("成阵", "P:返工炼", "炼阵 黄品叠翠盘根阵"),
    ))

asyncio.run(main())

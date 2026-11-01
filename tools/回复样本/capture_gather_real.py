import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
FENCE = chr(96) * 3


def render(result):
    lines = []
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
        actions = getattr(reply.message, "actions", ())
        if actions:
            lines.append("按钮：" + "、".join(action.label for action in actions))
    return "\n".join(lines)


async def capture(path, title, cases):
    lines = ["# " + title + "（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(cases, start=1):
        result = await harness.run(uid, raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", path)


async def main():
    services = await harness.build()
    for uid, name in (("P:返工药", "返工药"), ("P:返工矿", "返工矿"), ("P:返工空G", "返工空G")):
        await harness.ensure_character(services, uid, name)
    await capture(BASE / "07-采药.md", "采药分支", [
        ("开始采药", "P:返工药", "采药"),
        ("采药进度", "P:返工药", "采药"),
        ("结束采药", "P:返工药", "结束采药"),
        ("无采药结束", "P:返工空G", "结束采药"),
        ("队伍开始", "P:返工丙", "采药"),
        ("队伍进度", "P:返工丙", "采药"),
        ("队伍结束", "P:返工丙", "结束采药"),
        ("道侣同行开始", "1684193123", "采药"),
        ("道侣同行进度", "1684193123", "采药"),
        ("道侣同行结束", "1684193123", "结束采药"),
    ])
    await capture(BASE / "08-采矿.md", "采矿分支", [
        ("开始采矿", "P:返工矿", "采矿"),
        ("采矿进度", "P:返工矿", "采矿"),
        ("结束采矿", "P:返工矿", "结束采矿"),
        ("无采矿结束", "P:返工空G", "结束采矿"),
        ("队伍开始", "P:返工丙", "采矿"),
        ("队伍进度", "P:返工丙", "采矿"),
        ("队伍结束", "P:返工丙", "结束采矿"),
        ("道侣同行开始", "1684193123", "采矿"),
        ("道侣同行进度", "1684193123", "采矿"),
        ("道侣同行结束", "1684193123", "结束采矿"),
    ])

asyncio.run(main())

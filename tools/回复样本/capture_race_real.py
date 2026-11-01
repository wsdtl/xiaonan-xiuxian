import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "12-种族.md"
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
        ("种族图鉴", "P:返工药", "种族"),
        ("人族详情", "P:返工药", "种族 人族"),
        ("种族不存在", "P:返工药", "种族 不存在"),
        ("人物种族入口", "P:返工药", "查看 返工药"),
        ("道侣种族入口", "1684193123", "查看 陆清和"),
    )
    lines = ["# 种族分支（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(cases, start=1):
        result = await harness.run(uid, raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

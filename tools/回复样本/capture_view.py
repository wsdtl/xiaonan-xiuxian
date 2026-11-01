import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from message.renderers.markdown import render_markdown

OUT = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本" / "01-查看.md"
FENCE = chr(96) * 3


async def main():
    services = await harness.build()
    cases = (
        ("本人姓名", "3456967675", "查看 初雪"),
        ("道侣姓名", "1684193123", "查看 陆清和"),
        ("自己别名", "3456967675", "查看 自己"),
        ("普通物品", "3456967675", "查看 清心散"),
        ("目标不存在", "3456967675", "查看 不存在的人"),
        ("旧道侣名", "1684193123", "查看 苏星遥"),
        ("伤势", "1684193123", "查看 灵息浮游"),
        ("敌人", "3456967675", "查看 山魈"),
        ("未结交道侣", "3456967675", "查看 白星遥"),
    )
    lines = ["# 查看分支（线上库副本）", ""]
    for label, uid, raw in cases:
        result = await harness.run(uid, raw)
        lines += ["## " + label, "", "命令：" + raw, "", FENCE + "text"]
        for reply in result.replies:
            if hasattr(reply.message, "document"):
                lines.append(render_markdown(reply.message.document))
            else:
                lines.append(str(getattr(reply.message, "content", reply.message)))
            actions = getattr(reply.message, "actions", ())
            if actions:
                lines.append("按钮：" + "、".join(action.label for action in actions))
        lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

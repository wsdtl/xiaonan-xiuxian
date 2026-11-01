import asyncio, pathlib, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.exploration import ExplorationStartCommand
from message.renderers.markdown import render_markdown

OUT = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本" / "05-战报.md"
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
    for uid, name in (("P:报告甲", "报告甲"), ("P:报告乙", "报告乙"), ("P:报告空", "报告空")):
        await harness.ensure_character(services, uid, name)

    # 个人：六场 1v1，战报栏应只留最近五条
    for index in range(6):
        await harness.run("P:报告甲", "切磋 报告乙")
        await harness.run("P:报告乙", "切磋 接受")
    # 组队：丙/丁 的探险战报
    await services.core.exploration.start(
        ExplorationStartCommand("P:返工丙", "报告队伍", ("P:返工丙", "P:返工丁"), started_at=datetime.now(timezone.utc) - timedelta(minutes=2))
    )
    await harness.run("P:返工丙", "结束探险")
    for index in range(5):
        await services.core.exploration.start(
            ExplorationStartCommand("P:返工丙", f"报告队伍{index + 2}", ("P:返工丙", "P:返工丁"), started_at=datetime.now(timezone.utc) - timedelta(minutes=2))
        )
        await harness.run("P:返工丙", "结束探险")
    # 宗门：甲/乙 的宗门战战报
    await harness.run("P:返工甲", "宗门战 对手宗 10")
    await harness.run("P:返工乙", "宗门战 接受")

    cases = (
        ("个人五条上限", "P:报告甲"),
        ("组队战报", "P:返工丙"),
        ("组队五条上限", "P:返工丙"),
        ("宗门组队战报", "P:返工甲"),
        ("空列表", "P:报告空"),
    )
    lines = ["# 战报分支（线上库副本）", ""]
    for label, uid in cases:
        result = await harness.run(uid, "战报")
        lines += ["## " + label, "", "玩家：" + uid + "　命令：战报", "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

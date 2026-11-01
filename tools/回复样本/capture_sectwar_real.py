import asyncio, pathlib, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.database import SharedEntityMutation, TransactionCommand
from message.renderers.markdown import render_markdown

OUT = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本" / "04-宗门战.md"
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


async def expire(services, uid):
    records = await services.core.database.list_shared_entities("宗门战")
    active = [r for r in records if r.value.get("状态") == "战斗中"]
    if not active:
        return
    record = max(active, key=lambda r: r.updated_at)
    value = dict(record.value)
    value["结束时间"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    await services.core.database.commit(TransactionCommand(uid, "返工到期:" + record.entity_id, "返工到期", (SharedEntityMutation("宗门战", record.entity_id, value, record.version),), {}))


async def main():
    services = await harness.build()
    for uid, name in (("P:返工甲", "返工甲"), ("P:返工乙", "返工乙"), ("P:返工散", "返工散")):
        await harness.ensure_character(services, uid, name)
    await harness.ensure_character(services, "P:返工穷宗", "返工穷宗")
    try:
        await services.core.sect.create("P:返工穷宗", "返工穷宗建", "穷宗", (15, 17))
    except Exception:
        pass
    await harness.ensure_character(services, "P:返工宗员", "返工宗员")
    try:
        await services.core.sect.invite("P:返工甲", "P:返工宗员", "返工宗员邀")
        await services.core.sect.accept("P:返工宗员", "返工宗员接")
    except Exception:
        pass
    steps = [
        ("无宗门查看", "P:返工散", "宗门战"),
        ("散人约战", "P:返工散", "宗门战 对手宗 10"),
        ("押注不足", "P:返工穷宗", "宗门战 对手宗 10"),
        ("非宗主发起", "P:返工宗员", "宗门战 对手宗 10"),
        ("无战事介绍", "P:返工甲", "宗门战"),
        ("约战缺参数", "P:返工甲", "宗门战 对手宗"),
        ("押注非数字", "P:返工甲", "宗门战 对手宗 abc"),
        ("押注为零", "P:返工甲", "宗门战 对手宗 0"),
        ("约战自己宗门", "P:返工甲", "宗门战 返工宗 10"),
        ("约战不存在", "P:返工甲", "宗门战 不存在宗 10"),
        ("发起约战", "P:返工甲", "宗门战 对手宗 10"),
        ("重复约战", "P:返工甲", "宗门战 对手宗 10"),
        ("接受即开战", "P:返工乙", "宗门战 接受"),
        ("开战后状态", "P:返工甲", "宗门战"),
    ]
    lines = ["# 宗门战分支（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(steps, start=1):
        result = await harness.run(uid, raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    await expire(services, "P:返工甲")
    result = await harness.run("P:返工甲", "宗门战")
    lines += ["## 8. 时间到后结算", "", "玩家：P:返工甲　命令：宗门战", "", FENCE + "text", render(result), FENCE, ""]
    steps2 = [
        ("再次约战后拒绝", "P:返工甲", "宗门战 对手宗 10"),
        ("拒绝宗门战", "P:返工乙", "宗门战 拒绝"),
        ("再次约战后撤回", "P:返工甲", "宗门战 对手宗 10"),
        ("撤回宗门战", "P:返工甲", "宗门战 撤回"),
        ("无待处理接受", "P:返工乙", "宗门战 接受"),
        ("无待处理拒绝", "P:返工乙", "宗门战 拒绝"),
        ("无待处理撤回", "P:返工甲", "宗门战 撤回"),
    ]
    for label, uid, raw in steps2:
        result = await harness.run(uid, raw)
        lines += ["## " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

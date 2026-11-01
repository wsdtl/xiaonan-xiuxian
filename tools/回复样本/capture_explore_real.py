import asyncio, json, pathlib, sqlite3, sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.database import StateAddress, StateMutation, TransactionCommand
from game.core.exploration import ExplorationStartCommand
from message.renderers.markdown import render_markdown

OUT = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本" / "02-探险.md"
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


async def boost(services, uid):
    snap = await services.core.database.get(StateAddress(uid, "character", "main"))
    value = dict(snap.value)
    attrs = dict(value.get("属性") or {})
    res = dict(value.get("资源") or {})
    attrs.update({"攻击": 100000, "防御": 100000, "血气上限": 1000000, "精神上限": 1000000, "神魂上限": 1000000, "速度": 1000})
    res.update({"血气": 1000000, "精神": 1000000, "神魂": 1000000})
    value["属性"] = attrs; value["资源"] = res
    await services.core.database.commit(TransactionCommand(uid, "返工强化:" + uid, "测试强化", (StateMutation(uid, "character", "main", value, snap.version),), {}))


def clear_exploration(uid: str) -> None:
    path = pathlib.Path(__file__).parent / "测试库" / "game.db"
    conn = sqlite3.connect(path)
    row = conn.execute("SELECT state_json FROM player_state WHERE user_id=?", (uid,)).fetchone()
    if row:
        data = json.loads(row[0])
        for key in list(data):
            if key.startswith(("exploration_session", "exploration_battle", "exploration_settlement", "exploration_latest")):
                del data[key]
        conn.execute("UPDATE player_state SET state_json=? WHERE user_id=?", (json.dumps(data, ensure_ascii=False), uid))
        conn.commit()
    conn.close()


async def main():
    services = await harness.build()
    for uid in ("P:返工丙", "P:返工丁", "P:返工满", "P:返工探", "P:返工败"):
        clear_exploration(uid)
    for uid, name in (("P:返工探", "返工探"), ("P:返工满", "返工满"), ("P:返工败", "返工败"), ("P:返工丙", "返工丙")):
        await harness.ensure_character(services, uid, name)
        try:
            await harness.run(uid, "结束探险")
        except Exception:
            pass

    steps = []
    # 普通开始 + 提前结束
    steps.append(("普通开始", "P:返工探", "探险"))
    steps.append(("普通进度", "P:返工探", "探险"))
    steps.append(("提前结束", "P:返工探", "结束探险"))
    await harness.ensure_character(services, "P:返工闲", "返工闲")
    steps.append(("无进行中探险", "P:返工闲", "结束探险"))
    # 失败：回拨 2 分钟，让第一场解锁后死
    await harness.ensure_character(services, "P:返工败", "返工败")
    await services.core.exploration.start(ExplorationStartCommand("P:返工败", "返工败局", ("P:返工败",), started_at=datetime.now(timezone.utc) - timedelta(minutes=2)))
    steps.append(("失败结算", "P:返工败", "结束探险"))
    # 满 6/6：强化后回拨 13 分钟
    await boost(services, "P:返工满")
    await services.core.exploration.start(ExplorationStartCommand("P:返工满", "返工满局", ("P:返工满",), started_at=datetime.now(timezone.utc) - timedelta(minutes=13)))
    steps.append(("满局进度", "P:返工满", "探险"))
    steps.append(("满局结算", "P:返工满", "结束探险"))
    # 队伍：丙/丁 已有队伍
    steps.append(("队伍开始", "P:返工丙", "探险"))
    steps.append(("队伍提前结束", "P:返工丙", "结束探险"))
    for uid in ("P:返工丙", "P:返工丁"):
        await boost(services, uid)
    await services.core.exploration.start(
        ExplorationStartCommand(
            "P:返工丙",
            "返工满队",
            ("P:返工丙", "P:返工丁"),
            started_at=datetime.now(timezone.utc) - timedelta(minutes=13),
        )
    )
    steps.append(("队伍长时进度", "P:返工丙", "探险"))
    steps.append(("队伍长时结束", "P:返工丙", "结束探险"))
    for uid, name in (("P:返工队败三", "返工队败三"), ("P:返工队败四", "返工队败四")):
        await harness.ensure_character(services, uid, name)
    await services.core.team.invite("P:返工队败三", "P:返工队败四", "返工败队邀三")
    await services.core.team.accept("P:返工队败四", "返工败队接三")
    await services.core.exploration.start(
        ExplorationStartCommand(
            "P:返工队败三",
            "返工败队三",
            ("P:返工队败三", "P:返工队败四"),
            started_at=datetime.now(timezone.utc) - timedelta(minutes=2),
        )
    )
    steps.append(("队伍失败进度", "P:返工队败三", "探险"))
    steps.append(("队伍失败结算", "P:返工队败三", "结束探险"))
    steps.append(("队伍无进行中", "P:返工队败三", "结束探险"))

    lines = ["# 探险分支（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(steps, start=1):
        result = await harness.run(uid, raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

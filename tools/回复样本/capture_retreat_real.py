import asyncio, json, pathlib, sqlite3, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.retreat import RetreatStartCommand

OUT = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本" / "06-闭关.md"
FENCE = chr(96) * 3


def render(result):
    lines = []
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
        actions = getattr(reply.message, "actions", ())
        if actions:
            lines.append("按钮：" + "、".join(action.label for action in actions))
    return "\n".join(lines)


def clear_retreat(uid: str) -> None:
    path = pathlib.Path(__file__).parent / "测试库" / "game.db"
    conn = sqlite3.connect(path)
    row = conn.execute("SELECT state_json FROM player_state WHERE user_id=?", (uid,)).fetchone()
    if row:
        data = json.loads(row[0])
        for key in list(data):
            if key.startswith("retreat_"):
                del data[key]
        conn.execute("UPDATE player_state SET state_json=? WHERE user_id=?", (json.dumps(data, ensure_ascii=False), uid))
        conn.commit()
    conn.close()


async def main():
    services = await harness.build()
    clear_retreat("1684193123")
    for uid, name in (("P:返工闭A", "返工闭A"), ("P:返工闭B", "返工闭B"), ("P:返工闭C", "返工闭C")):
        await harness.ensure_character(services, uid, name)
    steps = [
        ("开始闭关", "P:返工闭A", "闭关"),
        ("进行中进度", "P:返工闭A", "闭关"),
        ("提前出关", "P:返工闭A", "出关"),
        ("再次出关", "P:返工闭A", "出关"),
        ("无闭关出关", "P:返工闭C", "出关"),
    ]
    await services.core.retreat.start(
        RetreatStartCommand(
            "P:返工闭B",
            "返工闭关满局",
            ("P:返工闭B",),
            started_at=datetime.now(timezone.utc) - timedelta(minutes=31),
        )
    )
    steps += [
        ("满轮进度", "P:返工闭B", "闭关"),
        ("满轮出关", "P:返工闭B", "出关"),
        ("队伍开始", "P:返工丙", "闭关"),
        ("队伍进度", "P:返工丙", "闭关"),
        ("队伍出关", "P:返工丙", "出关"),
        ("道侣同行开始", "1684193123", "闭关"),
        ("道侣同行进度", "1684193123", "闭关"),
        ("道侣同行出关", "1684193123", "出关"),
    ]
    lines = ["# 闭关分支（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(steps, start=1):
        result = await harness.run(uid, raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

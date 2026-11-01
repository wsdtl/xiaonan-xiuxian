import asyncio, json, pathlib, sqlite3, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.retreat import RetreatStartCommand

BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "retreat-full-snippet.md"
DB = BASE / "测试库" / "game.db"
FENCE = chr(96) * 3

def clear(uid):
    conn = sqlite3.connect(DB)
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
    for uid, name in (("P:队关甲", "队关甲"), ("P:队关乙", "队关乙")):
        await harness.ensure_character(services, uid, name)
        clear(uid)
    await services.core.team.invite("P:队关甲", "P:队关乙", "队关44邀")
    await services.core.team.accept("P:队关乙", "队关44接")
    await services.core.retreat.start(RetreatStartCommand("P:队关甲", "队关44", ("P:队关甲", "P:队关乙"), started_at=datetime.now(timezone.utc) - timedelta(minutes=31)))
    lines = []
    for index, (label, raw) in enumerate((("队伍满轮进度", "闭关"), ("队伍满轮出关", "出关")), start=11):
        result = await harness.run("P:队关甲", raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：P:队关甲　命令：" + raw, "", FENCE + "text"]
        for reply in result.replies:
            lines.append(str(getattr(reply.message, "content", reply.message)))
        lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

import asyncio, json, pathlib, sqlite3, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.database import StateAddress, StateMutation, TransactionCommand
from game.core.exploration import ExplorationStartCommand

BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "team-full-snippet.md"
DB = BASE / "测试库" / "game.db"
FENCE = chr(96) * 3

def clear(uid):
    conn = sqlite3.connect(DB)
    row = conn.execute("SELECT state_json FROM player_state WHERE user_id=?", (uid,)).fetchone()
    if row:
        data = json.loads(row[0])
        for key in list(data):
            if key.startswith(("exploration_session", "exploration_battle", "exploration_settlement", "exploration_latest")):
                del data[key]
        conn.execute("UPDATE player_state SET state_json=? WHERE user_id=?", (json.dumps(data, ensure_ascii=False), uid))
        conn.commit()
    conn.close()

async def boost(services, uid):
    snap = await services.core.database.get(StateAddress(uid, "character", "main"))
    value = dict(snap.value)
    attrs = dict(value.get("属性") or {})
    res = dict(value.get("资源") or {})
    attrs.update({"攻击": 100000, "防御": 100000, "血气上限": 1000000, "精神上限": 1000000, "神魂上限": 1000000, "速度": 1000})
    res.update({"血气": 1000000, "精神": 1000000, "神魂": 1000000})
    value["属性"] = attrs; value["资源"] = res
    await services.core.database.commit(TransactionCommand(uid, "测试强化:" + uid, "测试强化", (StateMutation(uid, "character", "main", value, snap.version),), {}))

async def main():
    services = await harness.build()
    for uid, name in (("P:队满戊", "队满戊"), ("P:队满己", "队满己")):
        await harness.ensure_character(services, uid, name)
        clear(uid)
    await services.core.team.invite("P:队满戊", "P:队满己", "队满43邀")
    await services.core.team.accept("P:队满己", "队满43接")
    for uid in ("P:队满戊", "P:队满己"):
        await boost(services, uid)
    await services.core.exploration.start(ExplorationStartCommand("P:队满戊", "队满43", ("P:队满戊", "P:队满己"), started_at=datetime.now(timezone.utc) - timedelta(minutes=13)))
    lines = []
    for index, (label, raw) in enumerate((("队伍满局进度", "探险"), ("队伍满局结算", "结束探险")), start=15):
        result = await harness.run("P:队满戊", raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：P:队满甲　命令：" + raw, "", FENCE + "text"]
        for reply in result.replies:
            lines.append(str(getattr(reply.message, "content", reply.message)))
        lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

import asyncio, json, pathlib, sqlite3, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "duel-expired-snippet.md"
DB = BASE / "测试库" / "game.db"
FENCE = chr(96) * 3

async def main():
    services = await harness.build()
    await harness.ensure_character(services, "P:返工切甲", "返工切甲")
    await harness.ensure_character(services, "P:返工切乙", "返工切乙")
    await harness.run("P:返工切甲", "切磋 返工切乙")
    conn = sqlite3.connect(DB)
    row = conn.execute("SELECT state_json FROM player_state WHERE user_id=?", ("P:返工切乙",)).fetchone()
    data = json.loads(row[0])
    key = "duel_challenge/main" if "duel_challenge/main" in data else next(k for k in data if k.startswith("duel_challenge/"))
    value = dict(data[key]["value"])
    value["过期时间"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    data[key]["value"] = value
    conn.execute("UPDATE player_state SET state_json=? WHERE user_id=?", (json.dumps(data, ensure_ascii=False), "P:返工切乙"))
    conn.commit(); conn.close()
    result = await harness.run("P:返工切乙", "切磋 接受")
    lines = ["## 14. 切磋邀请过期", "", "玩家：P:返工切乙　命令：切磋 接受", "", FENCE + "text"]
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
    lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

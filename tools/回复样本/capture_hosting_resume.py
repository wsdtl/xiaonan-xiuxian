import asyncio, json, pathlib, sqlite3, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "hosting-resume-snippet.md"
DB = BASE / "测试库" / "game.db"
FENCE = chr(96) * 3

async def main():
    services = await harness.build()
    await harness.ensure_character(services, "P:返工托4", "返工托4")
    await harness.run("P:返工托4", "托管 探险")
    conn = sqlite3.connect(DB)
    row = conn.execute("SELECT state_json FROM player_state WHERE user_id=?", ("P:返工托4",)).fetchone()
    data = json.loads(row[0])
    key = next(k for k in data if k.startswith("hosting_session/"))
    data[key]["value"]["状态"] = "已暂停"
    conn.execute("UPDATE player_state SET state_json=? WHERE user_id=?", (json.dumps(data, ensure_ascii=False), "P:返工托4"))
    conn.commit(); conn.close()
    result = await harness.run("P:返工托4", "继续托管")
    lines = ["## 16. 继续托管成功", "", "玩家：P:返工托4　命令：继续托管", "", FENCE + "text"]
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
    lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

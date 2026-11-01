import asyncio, pathlib, sqlite3, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "11-行路.md"
FENCE = chr(96) * 3


def render(result):
    lines = []
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
        for action in getattr(reply.message, "actions", ()):
            lines.append("按钮：" + action.label)
    return "\n".join(lines)


async def main():
    services = await harness.build()
    await harness.ensure_character(services, "P:返工路", "返工路")
    conn = sqlite3.connect(BASE / "测试库" / "game.db")
    conn.execute("UPDATE player_location SET x=15, y=17, version=version+1 WHERE user_id=?", ("P:返工路",))
    conn.commit(); conn.close()
    cases = (
        ("去丹霞城", "P:返工路", "去 丹霞城"),
        ("前往溪隐台", "P:返工路", "前往 溪隐台"),
        ("已在当地", "P:返工路", "去 溪隐台"),
        ("坐标目的地", "P:返工路", "去 15 18"),
        ("缺少地点", "P:返工路", "去"),
        ("地点不存在", "P:返工路", "去 不存在的地方"),
        ("血气耗尽无法行路", "P:返工丙", "去 丹霞城"),
    )
    lines = ["# 行路分支（线上库副本）", ""]
    for index, (label, uid, raw) in enumerate(cases, start=1):
        result = await harness.run(uid, raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：" + uid + "　命令：" + raw, "", FENCE + "text", render(result), FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

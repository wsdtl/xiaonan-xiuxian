import asyncio, pathlib, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.gathering import GatheringStartCommand
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "mining-full-snippet.md"
FENCE = chr(96) * 3

async def main():
    services = await harness.build()
    await services.core.gathering.start(GatheringStartCommand("采矿", "1684193123", "采矿满轮", ("1684193123",), started_at=datetime.now(timezone.utc) - timedelta(minutes=31)))
    lines = []
    for index, (label, raw) in enumerate((("道侣满轮进度", "采矿"), ("道侣满轮结束", "结束采矿")), start=11):
        result = await harness.run("1684193123", raw)
        lines += ["## " + str(index) + ". " + label, "", "玩家：1684193123　命令：" + raw, "", FENCE + "text"]
        for reply in result.replies:
            lines.append(str(getattr(reply.message, "content", reply.message)))
        lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

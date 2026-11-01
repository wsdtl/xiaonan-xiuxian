import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.database import SharedEntityMutation, TransactionCommand
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "hosting-resume2-snippet.md"
FENCE = chr(96) * 3

async def main():
    services = await harness.build()
    await harness.ensure_character(services, "P:返工托5", "返工托5")
    await harness.run("P:返工托5", "托管 探险")
    records = await services.core.database.list_shared_entities("托管计划")
    record = next(r for r in records if "P:返工托5" in (r.value.get("参与用户") or ()))
    value = dict(record.value)
    value["状态"] = "已暂停"
    value["运行状态"] = "已暂停"
    await services.core.database.commit(TransactionCommand("P:返工托5", "返工暂停托管", "返工暂停", (SharedEntityMutation("托管计划", record.entity_id, value, record.version),), {}))
    result = await harness.run("P:返工托5", "继续托管")
    lines = ["## 16. 继续托管成功", "", "玩家：P:返工托5　命令：继续托管", "", FENCE + "text"]
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
    lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())

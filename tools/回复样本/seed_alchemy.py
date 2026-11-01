import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.asset import InventoryAdjustment
from game.core.database import TransactionCommand

async def main():
    services = await harness.build()
    snap = await services.core.asset.snapshot("3456967675")
    wanted = {"灵植", "灵矿", "兽宝"}
    chosen = {}
    for entry in snap.entries:
        if entry.subcategory in wanted and entry.subcategory not in chosen:
            chosen[entry.subcategory] = entry
    print([(k, v.content_id, v.grade_id, v.name) for k, v in chosen.items()])
    adjustments = [
        InventoryAdjustment(v.content_id, v.grade_id, 10)
        for v in chosen.values()
    ]
    plan = await services.core.asset.plan_inventory_changes("P:返工炼", adjustments)
    await services.core.database.commit(
        TransactionCommand("P:返工炼", "返工炼丹材料", "测试材料", plan.operations, {})
    )
    print("seeded")

asyncio.run(main())

import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.asset import InventoryAdjustment
from game.core.database import TransactionCommand

MATERIALS = (
    "220052", "220021", "220020", "220035", "210002", "210004", "210006",
    "200001", "220005", "220032", "220086",
)

async def main():
    services = await harness.build()
    adjustments = [
        InventoryAdjustment(item_id, "01", 20)
        for item_id in dict.fromkeys(MATERIALS)
    ]
    plan = await services.core.asset.plan_inventory_changes("P:返工炼", adjustments)
    stones = await services.core.asset.plan_spirit_stone_change("P:返工炼", 20000)
    await services.core.database.commit(
        TransactionCommand(
            "P:返工炼",
            "返工炼制材料",
            "测试炼制材料",
            plan.operations + stones.operations,
            {},
        )
    )
    print("seeded")

asyncio.run(main())

"""洗根与易形共用的「消耗一枚丹药」计划。

两个玩法各扣自己那枚丹药，扣法一模一样：取纳戒里品级最低的一堆，没有就报
「缺少丹药」。抽在这里，免得两处各写一遍相同的取堆与扣减。

用法：

    inventory, stack = await consume_lowest_medicine(
        self._asset, game_user_id, self._medicine_id, self._medicine_name,
        missing=lambda name: MissingMedicine(name),
    )
    operations = inventory.operations + (plan.operation,)
"""

from __future__ import annotations

from collections.abc import Callable

from plugins.xiuxian.game.core.asset import AssetService, InventoryAdjustment


async def consume_lowest_medicine(
    asset: AssetService,
    game_user_id: str,
    medicine_id: str,
    medicine_name: str,
    *,
    missing: Callable[[str], Exception],
) -> tuple[object, object]:
    """取纳戒里最低品级的那堆丹药并扣一枚。

    返回 (扣减计划, 原堆)；纳戒里没有时抛 `missing(medicine_name)`。
    """

    stacks = await asset.inventory_stacks(game_user_id, medicine_id)
    if not stacks:
        raise missing(medicine_name)
    stack = min(stacks, key=lambda value: value.grade.order)
    inventory = await asset.plan_inventory_changes(
        game_user_id,
        (InventoryAdjustment(medicine_id, stack.grade.grade_id, -1),),
    )
    return inventory, stack


__all__ = ["consume_lowest_medicine"]

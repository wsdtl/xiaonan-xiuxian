"""按单场战果分配已生成的战利品。"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from plugins.xiuxian.game.core.data import JsonDataError, boolean, require_mapping, sequence
from plugins.xiuxian.game.core.enemy import EnemyDrop, EnemyReward


@dataclass(frozen=True)
class LootRules:
    build_order: tuple[str, ...]
    spread_build_drops: bool

    @classmethod
    def load(cls, raw: Mapping[str, object], card_categories: tuple[str, ...]) -> LootRules:
        if set(raw) != {"堆叠资源", "构筑件"} or raw.get("堆叠资源") != {
            "分配": "按玩家均分", "余数": "不重复抽签",
        }:
            raise JsonDataError("战利品分配.堆叠资源须按玩家均分，余数不重复抽签")
        build = require_mapping(raw.get("构筑件"), "战利品分配.构筑件")
        order = tuple(sequence(build.get("类别顺序"), "构筑件.类别顺序"))
        categories = (*card_categories, "武器")
        if (set(build) != {"类别顺序", "同场优先分散"} or len(order) != len(categories)
                or not all(isinstance(kind, str) for kind in order) or set(order) != set(categories)):
            raise JsonDataError("构筑件.类别顺序须包含武器及每个构筑卡类别各一次")
        return cls(order, boolean(build.get("同场优先分散"), "构筑件.同场优先分散"))


@dataclass
class PlayerLoot:
    spirit_stones: int = 0
    items: Counter[tuple[str, str]] = field(default_factory=Counter)
    weapons: list[dict[str, object]] = field(default_factory=list)


def eligible_loot_players(
    living_players: set[str], participants: Sequence[str], *, defeated: bool, all_dead_fallback: bool,
) -> set[str]:
    """角色存活由玩法判定，这里把资格归到唯一的玩家编号。"""
    if living_players:
        return living_players
    return set(participants) if defeated and all_dead_fallback else set()


def allocate_battle_loot(
    rewards: Sequence[EnemyReward], receivers: set[str], rules: LootRules, *, seed: int,
) -> dict[str, PlayerLoot]:
    """先汇总同类资源，再按稳定的玩家顺序及场次种子确定归属。"""
    ordered = sorted(receivers)
    result = {player: PlayerLoot() for player in ordered}
    if not ordered:
        return result

    stones = 0
    stacks: Counter[tuple[str, str]] = Counter()
    build_drops: dict[str, list[EnemyDrop]] = {category: [] for category in rules.build_order}
    for reward in rewards:
        stones += reward.spirit_stones
        build_drops["武器"].extend(reward.weapon_drops)
        for drop in reward.drops:
            if drop.category in build_drops:
                build_drops[drop.category].append(drop)
            else:
                stacks[drop.item_id, drop.grade_id] += drop.quantity

    # 构筑抽签与余数各用独立随机序列，减少不同奖励之间的联动。
    source = random.Random(seed)
    stack_source = random.Random(source.getrandbits(64))
    build_source = random.Random(source.getrandbits(64))
    share, remainder = divmod(stones, len(ordered))
    for loot in result.values():
        loot.spirit_stones = share
    for player in stack_source.sample(ordered, remainder):
        result[player].spirit_stones += 1
    for key, quantity in sorted(stacks.items()):
        share, remainder = divmod(quantity, len(ordered))
        if share:
            for loot in result.values():
                loot.items[key] = share
        for player in stack_source.sample(ordered, remainder):
            result[player].items[key] += 1

    remaining = ordered.copy()
    for category in rules.build_order:
        for drop in build_drops[category]:
            for _ in range(drop.quantity):
                receiver = build_source.choice(remaining)
                loot = result[receiver]
                if category == "武器":
                    loot.weapons.append({"编号": drop.weapon_id, "器阶": drop.weapon_stage, "等级": drop.weapon_level})
                else:
                    loot.items[drop.item_id, drop.grade_id] += 1
                if rules.spread_build_drops:
                    remaining.remove(receiver)
                    if not remaining:
                        remaining = ordered.copy()
    return result

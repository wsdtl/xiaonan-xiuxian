"""整套人物装配的内部计划器；复用角色原有实体、品级与器阶规则。"""

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from game.core.asset import ItemRef, format_item_ref
from game.core.database import StateAddress, StateMutation

from .contracts import (
    CharacterAssemblyPlan,
    CharacterCultivationError,
    CharacterStateError,
)

if TYPE_CHECKING:
    from .service import CharacterService


async def plan_assembly(
    service: "CharacterService",
    game_user_id: str,
    build: Mapping[str, Sequence[Mapping[str, str] | None]],
) -> CharacterAssemblyPlan:
    from .service import _mutable_equipped_weapon

    categories = ("功法", "真意")
    if set(build) != {*categories, "器律"}:
        raise CharacterCultivationError("整套装配必须包含功法、真意和器律")
    snapshots = await service._database.get_many(
        tuple(
            StateAddress(game_user_id, kind, "main")
            for kind in ("cultivation", "weapon")
        )
    )
    states = {value.address.state_type: value for value in snapshots}
    if len(states) != 2:
        raise CharacterStateError("人物缺少修行槽或武器")
    cultivation = dict(states["cultivation"].value)
    if service._sect_library is not None:
        cultivation = dict(
            await service._sect_library.effective_cultivation(game_user_id, cultivation)
        )
    weapon_state = dict(states["weapon"].value)
    weapon = _mutable_equipped_weapon(weapon_state)
    operations = []
    changed = 0
    for category in categories:
        old_slots = list(cultivation[category])
        chosen = list(build[category])
        if len(chosen) > len(old_slots):
            raise CharacterCultivationError(f"{category }槽位只有{len (old_slots )}个")
        chosen.extend([None] * (len(old_slots) - len(chosen)))
        seen = set()
        for index, entry in enumerate(chosen):
            old = old_slots[index]
            if entry is not None:
                _, _, content_id, grade = service._equip_target(
                    game_user_id, category, index + 1, entry["编号"], entry["品级"]
                )
                if content_id in seen:
                    raise CharacterCultivationError(f"{category }不能重复装配同一内容")
                seen.add(content_id)
                entry = {"编号": content_id, "品级": grade.grade_id}
            if entry is None and old is None:
                continue
            if (
                old is not None
                and entry is not None
                and all(old.get(key) == value for key, value in entry.items())
            ):
                chosen[index] = old
                continue
            changed += 1
            chosen[index] = entry
            if entry is not None:
                ownership = await service._asset.cultivation_ownership(
                    game_user_id, category, entry["编号"], entry["品级"]
                )
                # 所有权也参与版本检查，避免校验后被并发升级或移除。
                operations.append(
                    StateMutation(
                        game_user_id,
                        "cultivation_library",
                        ownership.state_key,
                        {
                            "编号": ownership.content_id,
                            "品级": ownership.grade.grade_id,
                        },
                        ownership.version,
                    )
                )
        cultivation[category] = chosen
    stage_name = str(weapon["器阶"])
    limit = service._forging.stage_by_name(stage_name).open_law_slots
    laws = list(build["器律"])
    if len(laws) > limit:
        raise CharacterCultivationError(f"当前武器只开放{limit }个器律孔")
    laws.extend([None] * (limit - len(laws)))
    old_laws = list(weapon["器律"])
    old_laws.extend([None] * (limit - len(old_laws)))
    law_costs: Counter[str] = Counter()
    for index, entry in enumerate(laws):
        law_id = None if entry is None else entry["编号"]
        if entry is not None:
            if entry["品级"]:
                raise CharacterCultivationError("器律不使用品级")
            law = service._data.entity("器律", law_id)
            if not service._forging.law_allowed_stage(stage_name, str(law["器阶"])):
                raise CharacterCultivationError("该器律的器阶高于当前武器")
        if law_id != old_laws[index]:
            changed += 1
            if law_id is not None:
                law_costs[law_id] += 1
        laws[index] = law_id
    for law_id, count in law_costs.items():
        plan = await service._asset.plan_law_reserve_consumption(
            game_user_id, law_id, quantity=count
        )
        operations.append(plan.operation)
    weapon["器律"] = laws
    operations.extend(
        (
            StateMutation(
                game_user_id,
                "cultivation",
                "main",
                cultivation,
                states["cultivation"].version,
            ),
            StateMutation(
                game_user_id, "weapon", "main", weapon_state, states["weapon"].version
            ),
        )
    )
    return CharacterAssemblyPlan(tuple(operations), changed)

"""整套人物装配的内部计划器；复用角色原有实体、品级规则。"""

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from plugins.xiuxian.game.core.database import StateAddress, StateMutation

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
    categories = service._data.build_card_sections()
    if set(build) - {"武器"} != set(categories):
        raise CharacterCultivationError("整套装配必须包含功法和真意")
    snapshot = await service._database.get(StateAddress(game_user_id, "cultivation", "main"))
    if snapshot is None:
        raise CharacterStateError("人物缺少修行槽")
    cultivation = dict(snapshot.value)
    if service._sect_library is not None:
        cultivation = dict(
            await service._sect_library.effective_cultivation(game_user_id, cultivation)
        )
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
                target = service._equip_target(
                    game_user_id, category, index + 1, entry["编号"], entry["品级"]
                )
                content_id, grade = target.content_id, target.grade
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
                        check_only=True,
                    )
                )
        cultivation[category] = chosen
    # 武器：按编号找持有实例（唯一）后切换装备；武器不是修行槽，走 weapon 状态。
    weapon_values = build.get("武器", ())
    weapon_entry = weapon_values[0] if weapon_values else None
    if weapon_entry is not None:
        weapon_id = str(weapon_entry["编号"])
        profile = await service.profile(game_user_id)
        if profile.weapon.content_id != weapon_id:
            instances = await service.weapon_instances(game_user_id)
            matches = [
                row for row in instances if str(row.get("编号") or "") == weapon_id
            ]
            if len(matches) != 1:
                raise CharacterCultivationError(
                    f"武器 {weapon_id} 持有实例不是唯一,无法确定装备"
                )
            operations.append(
                await service.plan_weapon_equip(
                    game_user_id, weapon_uid=str(matches[0].get("唯一编号") or "")
                )
            )
            changed += 1
    operations.append(
        StateMutation(game_user_id, "cultivation", "main", cultivation, snapshot.version)
    )
    return CharacterAssemblyPlan(tuple(operations), changed)

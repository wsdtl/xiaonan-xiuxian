"""组合根的使用端口适配：把各 feature 接到统一使用网关上。"""

from __future__ import annotations

from typing import Any

from plugins.xiuxian.game.core.asset import ItemRef, format_item_ref
from plugins.xiuxian.game.core.formation import FormationChoiceError

from plugins.xiuxian.game.features.fudan import MedicineFeatureConflictError, MedicineFeatureError, MedicineUseRequest
from plugins.xiuxian.game.features.renwu_peiyang import CharacterCultivationConflictError, CharacterCultivationFeatureError
from plugins.xiuxian.game.features.shiyong import (
    UseAction,
    UseChoiceError,
    UseDescription,
    UseError,
    UseOption,
    UsePort,
    UseRequest,
)
from plugins.xiuxian.game.features.xiantian_lingbao import InnateTreasureEquipRequest


def build_use_ports(
    renwu_peiyang: Any,
    xiantian_lingbao: Any,
    fudan: Any,
    buzhen: Any,
) -> dict[str, UsePort]:
    async def cultivation_target(request: UseRequest):
        try:
            return await renwu_peiyang.resolve_use_target(
                request.game_user_id, request.item_id, request_id=request.request_id
            )
        except CharacterCultivationFeatureError as exc:
            raise UseError(str(exc), code=exc.code, subject=exc.subject) from exc
        except CharacterCultivationConflictError as exc:
            raise UseError(code="conflict") from exc

    async def describe_peiyang(request: UseRequest) -> UseDescription:
        target = await cultivation_target(request)
        options = tuple(UseOption("", slot, str(slot)) for slot in target.slots)
        return UseDescription(
            display=f"{request .grade }{target .name }",
            options=options,
            position_default="1" if options else "",
        )

    async def execute_peiyang(request: UseRequest) -> object:
        target = await cultivation_target(request)
        try:
            return await renwu_peiyang.use(
                request.game_user_id,
                request.request_id,
                target,
                request.grade,
                request.position,
            )
        except CharacterCultivationFeatureError as exc:
            raise UseError(str(exc), code=exc.code, subject=exc.subject) from exc
        except CharacterCultivationConflictError as exc:
            raise UseError(code="conflict") from exc

    async def describe_law(request: UseRequest) -> UseDescription:
        player = await cultivation_target(request)
        options = tuple(UseOption("", slot, str(slot)) for slot in player.slots)
        return UseDescription(
            display=request.name,
            options=options,
            position_default="1" if options else "",
        )

    async def describe_treasure(request: UseRequest) -> UseDescription:
        return UseDescription(display=request.name)

    async def execute_treasure(request: UseRequest) -> object:
        return await xiantian_lingbao.equip(
            InnateTreasureEquipRequest(
                request.game_user_id, request.request_id, request.item_id
            )
        )

    async def describe_fudan(request: UseRequest) -> UseDescription:
        return UseDescription(display=f"{request .grade }{request .name }")

    async def execute_fudan(request: UseRequest) -> object:
        try:
            return await fudan.use(
                MedicineUseRequest(
                    request.game_user_id,
                    request.request_id,
                    "人物",
                    request.item_id,
                    request.grade,
                )
            )
        except MedicineFeatureError as exc:
            raise UseError(code=exc.code) from exc
        except MedicineFeatureConflictError as exc:
            raise UseError(code="conflict") from exc

    async def describe_buzhen(request: UseRequest) -> UseDescription:
        return UseDescription(display=request.name)

    async def execute_buzhen(request: UseRequest) -> object:
        identifier = format_item_ref(
            ItemRef(
                item=request.item_id if request.grade.isdigit() else request.name,
                grade=request.grade,
                treasure=request.treasure,
                extra=request.extra,
            )
        )
        try:
            return await buzhen.arm(request.game_user_id, request.request_id, identifier)
        except FormationChoiceError as exc:
            raise UseChoiceError(str(exc), tuple(
                UseAction(candidate.label, "使用 " + candidate.key_tail)
                for candidate in exc.candidates
            )) from exc

    return {
        "renwu_peiyang": UsePort(describe_peiyang, execute_peiyang),
        "law": UsePort(describe_law, execute_peiyang),
        "xiantian_lingbao": UsePort(describe_treasure, execute_treasure),
        "fudan": UsePort(describe_fudan, execute_fudan),
        "buzhen": UsePort(describe_buzhen, execute_buzhen),
    }


__all__ = ["build_use_ports"]

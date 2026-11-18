"""宗门洞天生产设施命令。"""

from __future__ import annotations

from game.app import current_game_services
from game.features.zongmen_sheshi import FormationChoiceError, SectFacilityFeatureError

from . import refining_reply
from ..reply_composer import send_game_reply
from typing import Any


def _parse_grade(identifier: str, grades: tuple[str, ...]) -> tuple[str, str]:
    parts = identifier.split()
    if parts:
        token = parts[0]
        for name in grades:
            short = name.removesuffix("品")
            for prefix in (name, short):
                if token.startswith(prefix):
                    rest = token[len(prefix) :]
                    return name, " ".join(([rest] if rest else []) + parts[1:]).strip()
    return (grades[0] if grades else "黄品"), identifier


async def dispatch(
    facility: str, game_user_id: str, query: str, request_id: str, manager: Any
) -> None:
    feature = current_game_services().features.zongmen_sheshi
    parts = query.split()
    try:
        if facility == "炼器":
            if not parts:
                value = await feature.page(facility, game_user_id)
                await send_game_reply(refining_reply.page(feature.copy(), value))
                return
            if parts[0] in feature.grades("炼器") and len(parts) <= 2:
                page = int(parts[1]) if len(parts) == 2 else 1
                value = await feature.page(facility, game_user_id, parts[0], page)
                await send_game_reply(refining_reply.page(feature.copy(), value))
                return
            identifier = " ".join(parts).strip()
            replay = await feature.replay(facility, game_user_id, request_id, identifier)
            if replay is not None:
                await send_game_reply(refining_reply.completed(feature.copy(), replay))
                return
            preview = await feature.preview(facility, game_user_id, identifier)
            if preview.assessment.can_forge:
                value = await feature.craft(
                    facility, game_user_id, request_id, identifier
                )
                await send_game_reply(refining_reply.completed(feature.copy(), value))
            else:
                await send_game_reply(refining_reply.preview(feature.copy(), preview))
            return
        if facility == "炼丹":
            if not parts:
                value = await feature.page(facility, game_user_id)
                await send_game_reply(refining_reply.page(feature.copy(), value))
                return
            if parts[0] in feature.alchemy_categories() and len(parts) <= 2:
                page = int(parts[1]) if len(parts) == 2 else 1
                value = await feature.page(facility, game_user_id, parts[0], page)
                await send_game_reply(refining_reply.page(feature.copy(), value))
                return
            grade, identifier = _parse_grade(" ".join(parts), feature.grades("炼丹"))
            replay = await feature.replay(facility, game_user_id, request_id, identifier, grade)
            if replay is not None:
                await send_game_reply(refining_reply.completed(feature.copy(), replay))
                return
            preview = await feature.preview(facility, game_user_id, identifier, grade)
            if preview.assessment.can_refine:
                value = await feature.craft(
                    facility, game_user_id, request_id, identifier, grade
                )
                await send_game_reply(refining_reply.completed(feature.copy(), value))
            else:
                await send_game_reply(refining_reply.preview(feature.copy(), preview))
            return
        if not parts:
            value = await feature.page(facility, game_user_id)
            await send_game_reply(refining_reply.page(feature.copy(), value))
            return
        action = parts[0]
        if action.isdigit() and len(parts) == 1:
            value = await feature.page(facility, game_user_id, page=int(action))
            await send_game_reply(refining_reply.page(feature.copy(), value))
            return
        grade, identifier = _parse_grade(action, feature.grades("炼阵"))
        investments = _investments(parts[1:], feature.copy()["错误"]["圣品投入"])
        if investments and grade != "圣品":
            raise ValueError(feature.copy()["错误"]["圣品追加"])
        replay = await feature.replay(facility, game_user_id, request_id, identifier, grade, investments)
        if replay is not None:
            await send_game_reply(refining_reply.completed(feature.copy(), replay))
            return
        preview = await feature.preview(
            facility, game_user_id, identifier, grade, investments
        )
        if preview.assessment.can_form:
            value = await feature.craft(
                facility, game_user_id, request_id, identifier, grade, investments
            )
            await send_game_reply(refining_reply.completed(feature.copy(), value))
        else:
            await send_game_reply(refining_reply.preview(feature.copy(), preview))
    except FormationChoiceError as exc:
        await send_game_reply(refining_reply.choose(feature.copy(), exc))
    except (SectFacilityFeatureError, ValueError) as exc:
        await send_game_reply(
            refining_reply.error(
                feature.copy(),
                str(exc),
                feature.format_actions(feature.copy()["通用"][f"页面{facility }"]),
            )
        )


def _investments(values: list[str], overflow_hint: str) -> dict[str, int] | None:
    if not values:
        return None
    if len(values) != 3 or any(not value.isdigit() for value in values):
        raise ValueError(overflow_hint)
    return {"兽宝": int(values[0]), "灵矿": int(values[1]), "灵植": int(values[2])}


__all__ = ["dispatch"]

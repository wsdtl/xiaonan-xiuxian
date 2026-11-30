"""人物和道侣突破的共享模板字段。"""


from launch import logger
from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.daolv_peiyang import (
    CompanionBreakthroughOffer, CompanionBreakthroughResult,
    CompanionCultivationConflictError, CompanionCultivationFeatureError,
)
from plugins.xiuxian.game.features.renwu_peiyang import (
    BreakthroughOffer, CharacterBreakthroughResult,
    CharacterCultivationConflictError, CharacterCultivationFeatureError,
)

from .message_dispatch import send_player_markdown


def success_values(result: CharacterBreakthroughResult | CompanionBreakthroughResult) -> dict[str, object]:
    realm = markdown_literal(result.realm_name)
    is_companion = isinstance(result, CompanionBreakthroughResult)
    treasure_name = "" if is_companion else result.treasure_name
    companion = markdown_literal(result.companion_name) if is_companion else ""
    return {
        "境界": realm,
        "道侣": companion,
        "丹药": {
            "名称": markdown_literal(result.medicine_name),
            "品级": markdown_literal(result.medicine_grade),
            "境界": realm,
            "道侣": companion,
        } if result.medicine_name else None,
        "灵宝名称": markdown_literal(treasure_name),
        "永久属性最低增量": None if is_companion else result.treasure_minimum,
    }


async def send_rejection(
    command: str,
    error: CharacterCultivationConflictError | CharacterCultivationFeatureError
    | CompanionCultivationConflictError | CompanionCultivationFeatureError,
    game_user_id: str, request_id: str,
    offer: BreakthroughOffer | CompanionBreakthroughOffer | None,
) -> None:
    preview = offer.preview if offer is not None else None
    if offer is not None and offer.preview.can_breakthrough:
        branch = "道侣突破-候选" if command == "道侣突破" else "突破-候选"
        values = {"拒绝": None, **_candidate_values(offer)}
    else:
        from plugins.xiuxian.game.features.peiyang_failures import BreakthroughFailure, BreakthroughUnknown

        failure = error if isinstance(error, BreakthroughFailure) else BreakthroughUnknown()
        if isinstance(failure, BreakthroughUnknown):
            logger.exception("突破失败: 命令 {} 用户 {} 请求 {}", command, game_user_id, request_id)
        branch = "道侣突破-失败" if command == "道侣突破" else "突破-失败"
        values = {"原因": failure.text()}
    await send_player_markdown(values, exit_key=branch)


def _candidate_values(offer: BreakthroughOffer | CompanionBreakthroughOffer) -> dict[str, object]:
    return {
        "来源境界": markdown_literal(offer.preview.realm_name),
        "目标境界": markdown_literal(offer.preview.next_realm_name),
        "候选列表": [
            {
                "名称": markdown_literal(candidate.name),
                "查看目标": candidate.medicine_id,
                "永久属性": [
                    {"名称": markdown_literal(name), "数值": value}
                    for name, value in candidate.permanent
                ],
            }
            for candidate in offer.candidates
        ],
    }

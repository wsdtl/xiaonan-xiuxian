"""查看与道侣存档共用的道侣面板。"""

from __future__ import annotations

from launch.paths import public_url
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.daolv_peiyang import (
    CompanionCultivationFeatureError,
    CompanionCultivationView,
)
from plugins.xiuxian.game.features.character_panel import CharacterPanel
from plugins.xiuxian.game.features.weizhi import CompanionView

from .presentation import item_reference, race_values
from .actions import action_calls, position_actions
from .character_overview import panel_values
from .message_dispatch import send_player_markdown


def _companion_values(
    view: CompanionView,
    cultivation: CompanionCultivationView | None,
    panel: CharacterPanel,
    *,
    race_number: str,
) -> dict[str, object]:
    laws = cultivation.weapon_law_slots if cultivation is not None else ()
    builds = cultivation.cultivation_slots if cultivation is not None else ()
    momentum = view.weapon_momentum_tiers
    return {
        "姓名": markdown_literal(view.name),
        "图片链接": (
            public_url(view.picture).replace(" ", "%20").replace(")", "%29")
            if view.picture else ""
        ),
        "种族": race_values(view.race, race_number) if view.race else None,
        "境界": markdown_literal(view.realm_name),
        "等级": view.level,
        "经验": view.experience,
        **panel_values(view.resources, view.attributes, panel),
        "修行构筑": [
            {
                "类别": markdown_literal(category),
                "条目": [
                    {
                        "名称": markdown_literal(item.name),
                        "品级": markdown_literal(item.grade_name),
                        "物品引用": item_reference(item.content_id, item.grade_id),
                    }
                    for item in items
                ],
            }
            for category, items in builds if items
        ],
        "当前武器": {
            "名称": markdown_literal(view.weapon_name),
            "器阶": markdown_literal(cultivation.weapon_stage) if cultivation is not None else "",
            "等级": view.weapon_level,
            "兵势": {"入场阶": momentum[0], "最高阶": momentum[1]} if momentum is not None else None,
            "器律": [
                {
                    "槽位": law.slot,
                    "名称": markdown_literal(law.name),
                    "查看目标": law.content_id,
                }
                for law in laws
            ],
            "已用器律槽": len(laws),
            "开放器律槽": cultivation.open_law_slots if cultivation is not None else 0,
        } if view.weapon_name else None,
    }


async def send_companion_page(
    game_user_id: str,
    companion_id: str,
    *,
    archive: CompanionCultivationView | None = None,
) -> bool:
    services = current_game_services()
    weizhi = services.features.weizhi
    view = await weizhi.inspect_companion(game_user_id, companion_id)
    if view is None:
        return False

    cultivation = archive
    if cultivation is None:
        try:
            cultivation = await services.features.daolv_peiyang.inspect(game_user_id)
        except CompanionCultivationFeatureError:
            pass
    if cultivation is not None and cultivation.definition.companion_id != view.companion_id:
        cultivation = None

    jiejiao = services.features.daolv_jiejiao
    interaction = await jiejiao.inspect_if_accessible(game_user_id, view.companion_id)
    actions = (
        action_calls(jiejiao.actions("查看", interaction))
        if interaction is not None
        else position_actions(weizhi.nearby_cultivator_actions())
    )
    race = services.features.zhongzu.find(view.race)
    await send_player_markdown(
        _companion_values(view, cultivation, weizhi.character_panel(), race_number=race.number if race else ""),
        exit_key="道侣存档-页面" if archive is not None else "查看-道侣",
        actions=actions,
        use_exit_fallback=True,
    )
    return True


__all__ = ["send_companion_page"]

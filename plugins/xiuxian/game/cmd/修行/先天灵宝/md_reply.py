"""灵宝谱全谱页面的 Markdown 字段与动作投影。"""

from __future__ import annotations

from message import SendAction
from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.xiantian_lingbao import InnateTreasureFeatureError, InnateTreasureView

from ...actions import pagination_actions
from ...presentation import innate_treasure_values


def catalog_values(view: InnateTreasureView) -> dict[str, object]:
    return {
        "总数": view.total_count,
        "当前页": view.page,
        "总页数": view.page_count,
        "灵宝列表": [
            {
                "序号": index,
                **innate_treasure_values(treasure),
            }
            for index, treasure in enumerate(view.owned, start=1)
        ],
        "多页": view.page_count > 1,
    }


def catalog_actions(view: InnateTreasureView, command: str) -> tuple[SendAction, ...]:
    pages = pagination_actions("treasure.page", command, view.page, view.page_count)
    # QQ 最多 25 枚按钮，预留两个出口和两个身份绑定按钮。
    if len(view.owned) + len(pages) > 21:
        return pages
    return pages + tuple(
        SendAction(
            f"treasure.view.{treasure.treasure_id}",
            treasure.name,
            f"查看 {treasure.treasure_id}",
            behavior="callback",
            style="secondary",
        )
        for treasure in view.owned
    )


def view_values(view: InnateTreasureView) -> dict[str, object]:
    values = catalog_values(view)
    active = view.active
    values["当前执掌"] = (
        {
            **innate_treasure_values(active),
            "说明": markdown_literal(active.description),
        }
        if active is not None
        else None
    )
    return values


def failure_values(error: InnateTreasureFeatureError) -> dict[str, object]:
    from plugins.xiuxian.game.features.xiantian_lingbao.failures import TreasureFailure, TreasureUnknown

    failure = error if isinstance(error, TreasureFailure) else TreasureUnknown()
    return {"原因": failure.text()}


__all__ = ["catalog_actions", "catalog_values", "failure_values", "view_values"]

"""道侣培养回复构造。"""

from __future__ import annotations


from ...actions import CommandAction
from ...presentation import candidate_lines, error_document

from typing import Sequence

from game.features.daolv_peiyang import (
    CompanionBreakthroughOffer,
    CompanionCultivationFeature,
    CompanionBreakthroughResult,
)
from game.features.daolv_shiyong import DaolvShiyongResult

from message import Action, DocumentMessage, M


def _render_candidates(
    feature: CompanionCultivationFeature,
    builder: object,
    offer: CompanionBreakthroughOffer | None,
    *,
    title_key: str,
) -> bool:
    """把「本境界全部可用突破丹」铺进卡片——与人物培养共用同一段渲染。"""

    if offer is None or not offer.preview.can_breakthrough:
        return False
    builder.line(M.command(feature.copy("突破", "无丹入口"), "道侣突破"))
    if not offer.candidates:
        # 满级时可直接突破，丹药仅提供可选的永久属性。
        # inline_section 统一生成栏目。
        builder.inline_section(
            feature.copy("突破", "可无丹").format_map(
                {"来源": offer.preview.realm_name, "目标": offer.preview.next_realm_name}
            ),
            icon="game.pill",
        )
        return True
    preview = offer.preview
    candidate_lines(
        builder,
        title=feature.copy("突破", title_key).format_map(
            {"来源": preview.realm_name, "目标": preview.next_realm_name}
        ),
        entries=tuple(
            (
                candidate.name,
                f"查看 {candidate.medicine_id}",
                "、".join(f"{name}+{value}" for name, value in candidate.permanent)
                or feature.copy("突破", "无永久属性"),
            )
            for candidate in offer.candidates
        ),
        footer=feature.copy("突破", "候选共").format_map(
            {"数量": len(offer.candidates)}
        ),
        footer_in_closing=True,
    )
    return True


def breakthrough(
    feature: CompanionCultivationFeature, result: CompanionBreakthroughResult
) -> DocumentMessage:
    text = feature.copy("突破", "道侣成功" if result.medicine_name else "道侣无丹成功").format_map(
        {
            "名称": result.companion_name,
            "品级": result.medicine_grade,
            "丹药": result.medicine_name,
            "境界": result.realm_name,
        },
    )
    return (
        M.document()
        .section("突破状态：成功", icon="game.spark")
        .line(text)
        .build()
    )


def error(
    feature: CompanionCultivationFeature,
    message: str,
    actions: Sequence[CommandAction] = (),
    offer: CompanionBreakthroughOffer | None = None,
) -> DocumentMessage:
    """失败回执：标题与状态词取自展示数据集，动作由玩法层给。

    突破失败时顺带把本境界全部候选丹列出来（`offer` 由命令层算好传进来）。
    """

    def add_candidates(builder: object) -> None:
        _render_candidates(feature, builder, offer, title_key="失败候选")

    return error_document(
        feature.copy("错误", "标题"),
        "game.pin_doc",
        feature.copy("错误", "失败"),
        message,
        tone="danger",
        actions=actions,
        render=add_candidates if offer is not None else None,
    )


def use_redirect(feature: object, result: DaolvShiyongResult) -> DocumentMessage:
    actions = tuple(
        Action(f"daolv-use-{index}", action.label, action.command)
        for index, action in enumerate(result.actions, start=1)
    )
    builder = (
        M.document()
        .section(result.title or "道侣使用", icon="game.cast")
        .line(result.message)
    )
    if actions:
        builder = builder.actions(actions)
    return builder.build()


def use_error(feature: object, message: str) -> DocumentMessage:
    return error_document(
        feature.copy("错误标题"),
        "game.pin_doc",
        feature.copy("错误状态"),
        message,
        tone="danger",
    )


__all__ = ["breakthrough", "error", "use_error", "use_redirect"]

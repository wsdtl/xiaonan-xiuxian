"""人物突破回复构造。"""

from __future__ import annotations


from ...actions import CommandAction
from ...presentation import candidate_lines, error_document

from typing import Sequence

from game.features.renwu_peiyang import (
    BreakthroughOffer,
    CharacterCultivationFeature,
    CharacterBreakthroughResult,
)

from message import DocumentMessage, M


def _render_candidates(
    feature: CharacterCultivationFeature,
    builder: object,
    offer: BreakthroughOffer | None,
    *,
    title_key: str,
) -> bool:
    """把「本境界全部可用突破丹」铺进卡片——查看页与失败卡共用这一段，只有文案键不同。

    丹名是无边框按钮：名字只作显示、句柄一律用编号（`查看 <编号>`）。
    放在 `line` 的槽位而不是 `field` 的标签位——后者会把 CommandLink 打回 repr。
    """

    if offer is None or not offer.preview.can_breakthrough:
        return False
    builder.line(M.command(feature.copy("突破", "无丹入口"), "突破"))
    if not offer.candidates:
        # 满级时可直接突破，丹药仅提供可选的永久属性。
        # inline_section 统一生成栏目。
        builder.inline_section(
            feature.copy("突破", "可无丹").format_map(
                {"来源": offer.preview.realm_name, "目标": offer.preview.next_realm_name}
            ),
            icon="game.seed",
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
    )
    return True


def breakthrough(
    feature: CharacterCultivationFeature, result: CharacterBreakthroughResult
) -> DocumentMessage:
    text = feature.copy("突破", "人物成功" if result.medicine_name else "人物无丹成功").format_map(
        {
            "品级": result.medicine_grade,
            "丹药": result.medicine_name,
            "境界": result.realm_name,
        }
    )
    builder = (
        M.document()
        .section("突破", icon="game.spark")
        .line(M.status("突破完成", tone="positive"), " ", text)
    )
    if result.treasure_activation is not None:
        activation = result.treasure_activation
        builder.section("灵宝", icon="game.amulet").field(
            activation.name, activation.summary
        )
    return builder.build()


def error(
    feature: CharacterCultivationFeature,
    message: str,
    actions: Sequence[CommandAction] = (),
    offer: BreakthroughOffer | None = None,
) -> DocumentMessage:
    """失败回执：标题与状态词取自展示数据集，动作由玩法层给。

    突破失败时顺带把本境界**全部**候选丹列出来（`offer` 由命令层算好传进来）——
    名字写错的人不用猜，照着点就行。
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
        hint=feature.copy("错误", "格式"),
        render=add_candidates if offer is not None else None,
    )


__all__ = ["breakthrough", "error"]

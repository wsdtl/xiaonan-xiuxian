"""炼器命令回复构造。"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from message import DocumentBuilder, DocumentMessage, M

from ...actions import CommandAction, message_actions
from ...presentation import error_document, sentence
from game.features.lianqi import (
    ForgingAction,
    ForgingCopy,
    ForgingLawList,
    ForgingMaterial,
    ForgingOverview,
    ForgingPreview,
    ForgingResult,
)


def text(copy: ForgingCopy, section: str, key: str, values: Mapping[str, object] | None = None) -> str:
    return copy.text[section][key].format_map(values or {})


def _facility(value: ForgingOverview | ForgingPreview) -> str:
    return value.facility.name if value.facility else "随身"


def _saving(value: ForgingPreview) -> str:
    return value.facility.saving_label() if value.facility else "无"


def overview(
    copy: ForgingCopy,
    value: ForgingOverview,
    actions: tuple[ForgingAction, ...],
) -> DocumentMessage:
    name = _facility(value)
    builder = (
        M.document()
        .section(f"炼器 · {name}", icon="game.dagger")
        .line(text(copy, "总览", "引言", {"设施": name}))
        .section(text(copy, "总览", "器阶"), icon="game.box")
    )
    for index, (stage, count) in enumerate(value.stage_counts, start=1):
        builder.item(
            index,
            M.command(stage, f"炼器目录 {stage}"),
            f" · {count}道器律",
        )
    kept = tuple(
        action for action in actions if not action.command.startswith("炼器目录")
    )
    return builder.actions(message_actions(kept)).build()


def law_list(copy: ForgingCopy, value: ForgingLawList) -> DocumentMessage:
    name = value.facility.name if value.facility else "随身"
    builder = (
        M.document()
        .section(f"炼器 · {name} · {value.stage}", icon="game.dagger")
    )
    for index, entry in enumerate(value.entries, start=1):
        builder.item(
            index,
            M.command(
                M.text(entry.law.name),
                f"查看 {entry.law.name}|炼器 {entry.law.name}",
            ),
        )
    return builder.build()


def preview(
    copy: ForgingCopy,
    value: ForgingPreview,
    actions: tuple[ForgingAction, ...],
    *,
    catalog: bool = False,
    material_names: Mapping[str, str] | None = None,
) -> DocumentMessage:
    name = _facility(value)
    builder = (
        M.document()
        .section(f"炼器 · {name}", icon="game.dagger")
        .line(text(copy, "总览", "引言", {"设施": name}))
    )
    if value.can_forge:
        builder.section(value.law.name, icon="game.box")
        builder.row((text(copy, "预览", "器阶"), value.law.stage))
        builder.field(
            text(copy, "预览", "灵石消耗"),
            f"{value.spirit_stone_cost} 黄品",
        )
        builder.field(text(copy, "预览", "材料节省"), _saving(value))
        if value.beast_materials:
            builder.section(text(copy, "预览", "兽宝"), icon="game.material")
            _materials(builder, value.beast_materials, show_relation=False)
        if value.mineral_materials:
            builder.section(text(copy, "预览", "矿材"), icon="game.box")
            _materials(builder, value.mineral_materials, show_relation=True)
    if catalog:
        builder.section(text(copy, "预览", "所需材料"), icon="game.material")
        names = material_names or {}
        for raw in value.law.materials:
            item_id = str(raw.get("编号") or "")
            label = names.get(item_id) or item_id
            builder.line(
                f"{label} · {raw.get('最低品级', '')}及以上 × {raw.get('数量', '')}"
            )
    elif value.missing_materials:
        builder.section(text(copy, "列表", "缺材"), icon="game.pin_doc")
        for index, missing in enumerate(value.missing_materials, start=1):
            trait = re.sub(r"（\d+）$", "", str(missing.trait))
            builder.item(index, f"{missing.category} · {trait} × {missing.quantity}")
    return builder.actions(message_actions(actions)).build()


def completed(
    copy: ForgingCopy,
    value: ForgingResult,
    actions: tuple[ForgingAction, ...],
) -> DocumentMessage:
    preview_value = value.preview
    name = _facility(preview_value)
    builder = (
        M.document()
        .inline_section("结果", M.status("完成", tone="positive"), icon="game.hammer")
        .section(f"炼器 · {name}", icon="game.dagger")
        .line(text(copy, "完成", "过程", {"设施": name}))
        .section(text(copy, "完成", "所得"), icon="game.box")
        .line(
            M.command(
                preview_value.law.name,
                f"查看 {preview_value.law.name}",
            ),
            f" · 器藏数量 {value.quantity_before}->{value.quantity_after}",
        )
    )
    if value.treasure_activation is not None:
        activation = value.treasure_activation
        builder.section("灵宝", icon="game.amulet").field(activation.name, activation.summary)
    return builder.actions(message_actions(actions)).build()


def error(
    copy: ForgingCopy,
    message: str,
    actions: Sequence[CommandAction] = (),
    *,
    command: str,
) -> DocumentMessage:
    builder = M.document().section(
        text(copy, "错误", "炼器"), icon="game.pin_doc"
    )
    from ...presentation import format_lines

    format_lines(builder, sentence(message))
    hint = text(copy, "错误", "格式")
    if hint not in sentence(message):
        builder.small(hint)
    if actions:
        builder.actions(message_actions(actions))
    return builder.build()


def _materials(builder: DocumentBuilder, materials: Sequence[ForgingMaterial], *, show_relation: bool) -> None:
    if not materials:
        builder.line(M.status("无", tone="muted"))
        return
    for index, material in enumerate(materials, start=1):
        relation = f" · {material.relation}" if show_relation else ""
        builder.item(
            index,
            M.command(M.text(f"{material.grade_name}{material.name}"), f"查看 {material.name}"),
            f" × {material.quantity} · {material.trait}{relation}",
        )


__all__ = ["completed", "error", "law_list", "overview", "preview", "text"]

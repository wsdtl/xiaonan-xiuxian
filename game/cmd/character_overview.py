"""人物面板的共享渲染：人物与查看自己共用同一份。"""

from __future__ import annotations

from collections.abc import Sequence

from message import DocumentBuilder, DocumentMessage, M

from launch.paths import public_url, static_path

from game.features.chakan_juese import CharacterOverviewResult
from game.features.weizhi import CompanionView

from .actions import CommandAction, message_actions

#: 资源名 -> 上限属性。展示层只决定“怎么画”，资源集合仍以 CharacterProfile.resources 为准。
_RESOURCE_MAX_ATTRIBUTE = {
    "血气": "血气上限",
    "神魂": "神魂上限",
    "精神": "精神上限",
    "护盾": "护盾上限",
}
_RESOURCE_ORDER = ("血气", "神魂", "精神")
_RESOURCE_TONE = {"血气": "health", "神魂": "spirit", "精神": "spirit"}
_RESOURCE_CAPS = frozenset(_RESOURCE_MAX_ATTRIBUTE.values())
_FINAL_ATTRIBUTES = (
    "血气上限",
    "神魂上限",
    "精神上限",
    "攻击",
    "防御",
    "速度",
)


def _final_attribute_fields(
    builder: DocumentBuilder,
    attributes: dict[str, int | float],
    resources: tuple[tuple[str, int | float], ...] | dict[str, int | float],
) -> None:
    """最终属性：血/魂/精合并当前值，攻/防/速直接列最终值。"""

    values = dict(resources)
    for name, cap_name in (
        ("血气", "血气上限"),
        ("神魂", "神魂上限"),
        ("精神", "精神上限"),
    ):
        cap = attributes.get(cap_name)
        if cap is None:
            continue
        builder.field(
            name,
            M.progress(
                values.get(name, cap),
                cap,
                tone=_RESOURCE_TONE.get(name, "spirit"),
                display="value",
            ),
        )
    basic = tuple(
        (name, _display_stat(name, attributes[name]))
        for name in ("攻击", "防御", "速度")
        if name in attributes
    )
    for index in range(0, len(basic), 2):
        builder.row(*basic[index : index + 2])


def _resource_fields(
    builder: DocumentBuilder,
    resources: tuple[tuple[str, int | float], ...],
    attributes: dict[str, int | float],
) -> None:
    """按 CharacterProfile.resources 逐个画资源，避免只认血气和精神。"""

    values = dict(resources)
    ordered = [name for name in _RESOURCE_ORDER if name in values]
    ordered.extend(name for name, _value in resources if name not in ordered)
    for name in ordered:
        if name == "护盾":
            continue
        value = values[name]
        cap_name = _RESOURCE_MAX_ATTRIBUTE.get(name, "")
        cap = attributes.get(cap_name, 0) if cap_name else 0
        if cap > 0:
            builder.field(
                name,
                M.progress(
                    value,
                    cap,
                    tone=_RESOURCE_TONE.get(name, "spirit"),
                    display="value",
                ),
            )
        else:
            builder.field(name, _display_number(value))




def overview_error() -> DocumentMessage:
    return (
        M.document()
        .section("提示", icon="game.pin_doc")
        .line(
            M.status("读取失败", tone="danger"), " 人物状态暂时无法读取，请稍后再试。"
        )
        .build()
    )


def overview(
    result: CharacterOverviewResult,
    unit: str,
    dna: str = "",
    bloodlines: tuple[str, ...] = (),
) -> DocumentMessage:
    character = result.character
    attributes = dict(character.attributes)
    builder = M.document()
    avatar = static_path("avatars", "player", f"{character.user_id}-96.png")
    if not avatar.is_file():
        avatar = static_path("avatars", "player", f"{character.user_id}.png")
    if avatar.is_file():
        builder.image(
            public_url("static", "avatars", "player", avatar.name),
            alt=character.name,
        )
    elif character.user_id.isdigit():
        builder.image(
            f"https://q.qlogo.cn/g?b=qq&nk={character.user_id}&s=96",
            alt=character.name,
        )
    builder = (
        builder.section("身份", icon="game.role")
        .row(
            ("性别", character.gender),
            (
                "种族",
                M.command(
                    character.race or "人族",
                    f"种族 {character.race or '人族'}",
                ),
            ),
            ("身份", character.character_type),
        )
        .row(("境界", character.realm_name), ("等级", character.level))
        .row(
            (
                "寿元",
                f"{character.age} / {character.lifespan} 岁"
                + ("（寿元将尽）" if character.lifespan_full else ""),
            ),
        )
        .row(
            ("经验", M.text(character.experience, tone="cultivation")),
            ("灵石", M.text(character.spirit_stones, tone="emphasis")),
            ("宗门贡献", character.sect_contribution),
        )
        .section("根性", icon="game.leaf")
    )
    element_parts: list[object] = []
    for index, (element, value) in enumerate(character.five_elements.items()):
        if index:
            element_parts.append(" ")
        element_parts.append(
            M.text(
                f"{element}{_display_number(value)}",
                tone=_element_tone(element),
            )
        )
    builder = builder.line(*element_parts)
    builder = (
        builder
        .section("状态", icon="game.seed")
        .row(
            *(
                (label, M.status(value, tone=_state_tone(value)))
                for label, value in result.states
            )
        )
        .section("位置", icon="game.pin")
        .field("地点", result.location_name or "野外")
        .row(("区域", result.region), ("地形", result.terrain))
        .row(
            ("坐标", f"{result.xy[0]}, {result.xy[1]}"),
            ("海拔", f"{result.altitude}{unit}"),
        )
        .section("最终属性", icon="game.swords")
    )
    _final_attribute_fields(builder, attributes, character.resources)
    # 血脉：DNA 与命中的血脉。没取到就不显示这一段（不许出现空栏目）。
    if dna:
        builder.section("血脉", icon="game.dna")
        builder.row(("DNA", dna))
        if bool(getattr(unit, "lifespan_full", False)):
            # 寿元将尽：血脉失效，加成不再生效（补救的路是传位）。
            builder.row(("血脉", "寿元将尽·血脉失效"))
    # 意境：六条路各自记阶、道行共享；一条都没点过就整段不显示（不许出现空栏目）。
    if character.yijing:
        builder.section("意境", icon="game.swirl")
        builder.row(("意境", "、".join(item.display for item in character.yijing)))
        builder.row(("道行", character.yijing[0].daoxing))
        behind = [item for item in character.yijing if item.missing]
        if behind:
            builder.line(
                "道行不足：" + "、".join(f"{item.display} 还差 {item.missing}" for item in behind)
            )
    primary = {
        "攻击",
        "防御",
        "速度",
        "命中率",
        "闪避率",
        "暴击率",
        "暴击伤害",
    }
    baselines = dict(result.attribute_baselines)
    secondary = tuple(
        item
        for item in character.attributes
        if item[0] not in primary
        and item[0] not in _RESOURCE_CAPS
        and item[1] != baselines.get(item[0], 0)
        and not (item[0] == "连击伤害" and attributes.get("连击率", 0) == 0)
    )
    if secondary:
        builder.section("加成", icon="game.spark")
        _append_pairs(builder, secondary)
    if result.injuries:
        builder.section("伤势", icon="game.blood_drop")
        for name, stacks in result.injuries:
            builder.line(
                M.command(f"{name} × {stacks}", f"查看 {name}")
            )
    else:
        builder.inline_section("伤势", M.status("无", tone="positive"), icon="game.blood_drop")
    builder.section("槽位", icon="game.hex").row(
        *(
            (category, f"{equipped}/{total}")
            for category, equipped, total in result.cultivation_usage
        )
    )
    for content in character.equipped_content:
        builder.field(
            f"{content.category}{content.slot}",
            M.text(content.grade_name or "")
            + (M.command(content.name, f"查看 {content.name}"),),
        )
    if result.innate_treasure is None:
        builder.inline_section(
            "灵宝", M.status("未执掌", tone="muted"), icon="game.amulet"
        )
    else:
        builder.section("灵宝", icon="game.amulet").field(
            "槽位",
            f"{result.innate_treasure_usage[0]}/{result.innate_treasure_usage[1]}",
        )
        builder.line(
            M.command(
                result.innate_treasure.name,
                f"查看 {result.innate_treasure.treasure_id}",
            ),
            ": ",
            result.innate_treasure.authority,
        )
    weapon = character.weapon
    builder.section("本命武器", icon="game.dagger")
    builder.row(
        ("名称", weapon.name),
        ("器阶", weapon.stage),
        ("等级", weapon.level),
    )
    builder.row(
        ("攻击", _display_number(weapon.attack)),
        ("经验", weapon.experience),
        ("器律", f"{len(weapon.equipped_laws)}/{weapon.open_law_slots}"),
    )
    for law in weapon.equipped_laws:
        builder.item(law.slot, M.command(law.name, f"查看 {law.name}"))
    builder.section("物资", icon="game.bag").row(
        ("种类", character.inventory.stack_count),
        ("总数", character.inventory.total_quantity),
    )
    # 用药联动：物资下面只留一枚无边框分支按钮，标签显示当前态，只填入。
    builder.line(
        M.command(
            "自动用药：开启" if character.automatic_medicine else "自动用药：关闭",
            "人药 开|人药 关|侣药 开|侣药 关",
        )
    )
    return builder.build()


def companion(
    view: CompanionView,
    icon: str,
    actions: Sequence[CommandAction] = (),
    cultivation: object | None = None,
) -> DocumentMessage:
    """道侣面板与人物面板同构：身份/资源/属性/修行构筑/本命武器。"""

    builder = M.document()
    avatar = static_path("avatars", "companion", f"{view.companion_id}-96.png")
    if not avatar.is_file():
        avatar = static_path("avatars", "companion", f"{view.companion_id}.png")
    if avatar.is_file():
        builder.image(
            public_url("static", "avatars", "companion", avatar.name),
            alt=view.name,
        )
    builder = (
        builder.section("身份", icon="game.role")
        .row(
            ("道侣", view.name),
            (
                "种族",
                M.command(view.race or "人族", f"种族 {view.race or '人族'}"),
            ),
            ("境界", view.realm_name),
        )
        .row(("等级", view.level), ("经验", M.text(view.experience, tone="cultivation")))
        .section("最终属性", icon="game.swords")
    )
    _final_attribute_fields(builder, dict(view.attributes), view.resources)
    names = getattr(cultivation, "cultivation_names", ()) or ()
    if names:
        for category, values in names:
            builder.section(f"修行构筑 {category}", icon="game.gear")
            values = list(values)
            for start in range(0, len(values), 2):
                chunk = values[start : start + 2]
                parts: list[object] = []
                for index, value in enumerate(chunk):
                    if index:
                        parts.append("、")
                    parts.append(M.command(str(value), f"查看 {value}"))
                builder.line(*parts)
    builder.section("本命武器", icon="game.dagger")
    stage = str(getattr(cultivation, "weapon_stage", "") or "")
    laws = tuple(getattr(cultivation, "weapon_law_names", ()) or ())
    builder.row(
        ("名称", view.weapon_name or "无"),
        ("器阶", stage or "—"),
        ("等级", view.weapon_level),
    )
    builder.row(
        ("攻击", f"{float(view.attributes.get('攻击', 0)):.1f}"),
        ("经验", view.weapon_experience),
        ("器律", f"{len(laws)}/{int(getattr(cultivation, 'open_law_slots', 0) or 0)}"),
    )
    for slot, law_name in laws:
        builder.item(int(slot), M.command(str(law_name), f"查看 {law_name}"))
    return builder.actions(message_actions(actions)).build()


def _append_pairs(builder: DocumentBuilder, values: tuple[tuple[str, int | float], ...]) -> None:
    for index in range(0, len(values), 2):
        builder.row(
            *(
                (name, _display_stat(name, value))
                for name, value in values[index : index + 2]
            )
        )


def _display_number(value: float) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _display_stat(name: str, value: float) -> str:
    rendered = _display_number(value)
    if name in {"命中率", "闪避率", "暴击率", "暴击伤害", "连击伤害"}:
        return rendered + "%"
    return rendered


def _element_tone(element: str) -> str:
    return {
        "金": "metal",
        "木": "wood",
        "水": "water",
        "火": "fire",
        "土": "earth",
        "无相": "formless",
    }.get(element, "muted")


def _state_tone(value: str) -> str:
    if any(word in value for word in ("重伤", "身死", "失败")):
        return "danger"
    if any(word in value for word in ("等待", "跟随", "托管", "进行")):
        return "warning"
    if any(word in value for word in ("休息", "空闲", "就绪", "正常")):
        return "positive"
    return "info"



__all__ = ["overview", "overview_error"]

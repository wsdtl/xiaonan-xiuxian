"""创建结果与人物面板的 Markdown 字段。"""

from __future__ import annotations


from ...presentation import item_reference, race_values
from ...character_overview import panel_values
from plugins.xiuxian.game.features.panel import CharacterPanel
from plugins.xiuxian.game.features.chakan_juese import CharacterOverviewResult
from plugins.xiuxian.game.features.chuangjian_renwu import CreateCharacterResult
from message.md_templates import markdown_literal


def created_values(result: CreateCharacterResult) -> dict[str, object]:
    return {
        "姓名": markdown_literal(result.name),
        "性别": markdown_literal(result.gender),
        "种族": markdown_literal(result.race),
        "境界": markdown_literal(result.realm_name),
        "等级": result.level,
        "出生地": markdown_literal(result.location_name),
        "区域": markdown_literal(result.region),
        "地形": markdown_literal(result.terrain),
        "横坐标": result.xy[0],
        "纵坐标": result.xy[1],
        "海拔": result.altitude,
        "海拔单位": markdown_literal(result.altitude_unit),
        "初始物资": [
            {"序号": index, "品级": markdown_literal(grade), "名称": markdown_literal(item_name), "数量": quantity}
            for index, (item_name, grade, quantity) in enumerate(
                result.initial_items, start=1
            )
        ],
    }


def overview_values(
    result: CharacterOverviewResult,
    panel: CharacterPanel,
    *,
    race_number: str = "",
    lookup: bool = False,
) -> dict[str, object]:
    """把人物总览结果整理成模板直接可用的展示数据。"""

    character = result.character
    attributes = dict(character.standing_attributes or character.attributes)
    weapon = character.weapon
    innate = result.innate_treasure
    return {
        "姓名": markdown_literal(character.name),
        "查看": lookup,
        "性别": markdown_literal(character.gender),
        "种族": race_values(character.race, race_number) if character.race else None,
        "身份": markdown_literal(character.character_type),
        "境界": markdown_literal(character.realm_name),
        "等级": character.level,
        "年龄": character.age,
        "寿元": character.lifespan,
        "寿元将尽": character.lifespan_full,
        "经验": character.experience,
        "灵石": character.spirit_stones,
        "宗门贡献": character.sect_contribution,
        "根性": [
            {"名称": markdown_literal(element), "数值": value}
            for element, value in character.five_elements.items()
        ],
        "状态": [
            {"名称": markdown_literal(label), "数值": markdown_literal(value)} for label, value in result.states
        ],
        "地点名称": markdown_literal(result.location_name),
        "地表": result.space_type == "地表",
        "空间类型": markdown_literal(result.space_type),
        "空间名称": markdown_literal(result.space_name),
        "区域": markdown_literal(result.region),
        "地形": markdown_literal(result.terrain),
        "横坐标": result.xy[0],
        "纵坐标": result.xy[1],
        "海拔": result.altitude,
        "海拔单位": markdown_literal(result.altitude_unit),
        **panel_values(dict(character.resources), attributes, panel),
        "血脉": [{"名称": markdown_literal(name)} for name in result.bloodlines],
        "基因": markdown_literal(character.dna),
        "血脉失效": bool(character.dna and result.bloodlines and character.lifespan_full),
        "伤势": [
            {
                "名称": markdown_literal(injury.name),
                "层数": injury.stacks,
                "查看目标": injury.injury_id,
            }
            for injury in result.injuries
        ],
        "槽位": [
            {"类别": markdown_literal(category), "已用": equipped, "上限": total}
            for category, equipped, total in result.cultivation_usage
            if equipped
        ],
        "已装备": [
            {
                "类别": markdown_literal(item.category),
                "槽位": item.slot,
                "物品引用": item_reference(item.content_id, item.grade),
                "品级": markdown_literal(item.grade_name),
                "名称": markdown_literal(item.name),
            }
            for item in character.equipped_content
        ],
        "灵宝": (
            {
                "名称": markdown_literal(innate.name),
                "权柄": markdown_literal(innate.authority),
                "查看目标": innate.treasure_id,
                "已用": result.innate_treasure_usage[0],
                "上限": result.innate_treasure_usage[1],
            }
            if innate is not None else None
        ),
        "当前武器": {
            "名称": markdown_literal(weapon.name),
            "器阶": markdown_literal(weapon.stage),
            "等级": weapon.level,
            "查看目标": weapon.content_id if weapon.content_id else "",
            "已用器律槽": len(weapon.equipped_laws),
            "开放器律槽": weapon.open_law_slots,
        } if weapon.name else None,
        "器律": [
            {"名称": markdown_literal(law.name), "槽位": law.slot, "查看目标": law.content_id}
            for law in weapon.equipped_laws
        ],
        "武器": [
            {
                "名称": markdown_literal(value.name),
                "器阶": markdown_literal(value.stage),
                "等级": value.level,
                "已装备": value.uid == weapon.uid,
                "可装备实例编号": value.uid
                if value.uid and value.uid != weapon.uid else "",
            }
            for value in character.weapons
        ] if len(character.weapons) > 1 else [],
        "种类数": character.inventory.stack_count,
        "总数量": character.inventory.total_quantity,
        "自动用药": character.automatic_medicine,
        "同行道侣用药": {"已开启": result.companion_automatic_medicine}
        if result.companion_automatic_medicine is not None else None,
    }


__all__ = ["created_values", "overview_values"]

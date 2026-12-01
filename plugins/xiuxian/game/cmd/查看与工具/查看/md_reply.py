"""正式实体详情的 Markdown 字段。"""

from collections.abc import Mapping, Sequence
from math import copysign
from urllib.parse import quote

from launch.paths import public_url
from plugins.xiuxian.game.web.pages import public_page_url
from message import SendAction
from plugins.xiuxian.game.core.combat import listener_display, listener_lines

from ...actions import navigation_button_label
from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.chakan_wupin import (
    GradePreview,
    ItemDetail,
    ItemGradeQueryError,
    ItemInspectionResult,
    MomentumTiming,
    WeaponDisplay,
    describe_weapon_timing,
)

from ...presentation import display_number

_CARD_SECTIONS = frozenset({"功法", "真意", "器律"})


NAVIGABLE_DEFINITION_SECTIONS = _CARD_SECTIONS | frozenset({"武器", "兑换码"})


DETAIL_SECTIONS = _CARD_SECTIONS | frozenset({
    "境界", "人物状态", "种族", "阵法", "先天灵宝", "敌人", "构筑", "道侣", "丹药",
    "基础物品", "伤势", "血脉", "战场环境", "武器", "兑换码",
})


def invalid_grade_values(error: ItemGradeQueryError) -> dict[str, object]:
    return {
        **_reference(error.detail.item_id, error.detail.name),
        "无品级": error.reason == "无品级",
        "查询品级": markdown_literal(error.grade),
    }


def definition_values(result: ItemInspectionResult) -> dict[str, object]:
    detail = result.detail
    if detail is None or detail.section not in DETAIL_SECTIONS:
        raise ValueError("查看定义缺少匹配的实体")

    related = {item.item_id: item.name for item in result.related_details}
    fields = detail.fields
    realm = state = race = formation = treasure = enemy = build = companion = medicine = None
    item = injury = bloodline = environment = weapon = card = None
    if detail.section == "境界":
        next_id = fields.get("下一境界")
        bounds = None
        if "等级下限" in fields and "等级上限" in fields:
            bounds = {"下限": fields["等级下限"], "上限": fields["等级上限"]}
        realm = {
            "等级区间": bounds,
            "下一境界": {
                "名称": markdown_literal(related.get(next_id, str(next_id))),
                "查看目标": next_id,
            } if next_id else None,
        }
    elif detail.section == "人物状态":
        state = {
            "可转入": [
                {"名称": markdown_literal(related.get(item_id, item_id))}
                for item_id in fields.get("可转入", ())
            ],
            "附近可见": (
                {"公开": fields["附近公开"]} if "附近公开" in fields else None
            ),
        }
    elif detail.section == "阵法":
        formation = [
            {
                "品级": markdown_literal(preview.name),
                "数量": preview.quantity,
                "阵势": {
                    "承载": display_number(stats.capacity),
                    "冲击": display_number(stats.impact),
                    "节点": stats.nodes,
                    "传导": display_number(stats.transmission),
                } if (stats := preview.formation_stats) is not None else None,
            }
            for preview in result.grade_previews
        ]
    elif detail.section == "先天灵宝":
        intervention = fields.get("规则介入")
        treasure = {
            "权柄": markdown_literal(fields.get("权柄", "")),
            "介入": {
                "节点": markdown_literal(intervention.get("节点", "")),
                "能力": markdown_literal(intervention.get("能力", "")),
                "数量": {"数值": intervention["数量"]} if "数量" in intervention else None,
            } if intervention is not None else None,
        }
    elif detail.section == "敌人":
        enemy = _enemy_values(fields)
        build = _build_values(
            {item.item_id: item for item in result.related_details}.get(fields.get("构筑")),
            related,
        )
    elif detail.section == "构筑":
        build = _build_values(detail, related, show_name=False)
    elif detail.section == "道侣":
        companion = _companion_values(fields)
    elif detail.section == "丹药":
        medicine = _medicine_values(result, detail)
    elif detail.section == "基础物品":
        item = {
            "持有品级": [
                {"品级": markdown_literal(grade.name), "数量": grade.quantity}
                for grade in result.held_grades
            ],
        }
    elif detail.section == "伤势":
        injury = _injury_values(result, fields)
    elif detail.section == "血脉":
        bloodline = _bloodline_values(result)
    elif detail.section == "战场环境":
        environment = [
            {
                "序号": index,
                "名称": markdown_literal(stage.name),
                "起始承伤百分比": f"{stage.threshold * 100:g}",
                "入阶效果": [f"入阶效果：{line}" for line in stage.entry_text],
                "常驻监听": stage.listener_text,
            }
            for index, stage in enumerate(result.environment_stages, start=1)
        ]
    elif detail.section in _CARD_SECTIONS:
        card = [_card_values(preview) for preview in result.grade_previews]
    elif detail.section == "武器" and result.weapon is not None:
        weapon = _weapon_values(result.weapon)
    elif detail.section == "种族":
        life = fields.get("寿元系数")
        race = {"寿元": {"倍率": life} if life is not None else None}
    return {
        "名称": markdown_literal(detail.name),
        "图片链接": public_url(detail.picture) if detail.picture else "",
        "境界": realm,
        "人物状态": state,
        "种族": race,
        "阵法": formation,
        "先天灵宝": treasure,
        "敌人": enemy,
        "构筑": build,
        "道侣": companion,
        "丹药": medicine,
        "基础物品": item,
        "伤势": injury,
        "血脉": bloodline,
        "战场环境": environment,
        "武器": weapon,
        "构筑卡品级": card,
        "仅百科": detail.section == "兑换码",
    }


def _weapon_timing_values(timing: MomentumTiming) -> dict[str, object]:
    view = describe_weapon_timing(timing)
    return {
        "指定状态": {
            "状态": markdown_literal(view.status),
            "获得状态": view.gains_status,
        } if view.status else None,
        "事件": markdown_literal(view.event_text),
    }


def _weapon_values(display: WeaponDisplay) -> dict[str, object]:
    momentum = display.momentum
    return {
        "攻魂系数": [
            {"名称": markdown_literal(stat.name), "数值": stat.value}
            for stat in display.coefficients
        ],
        "属性": [
            {"名称": markdown_literal(stat.name), "数值": stat.value, "单位": stat.unit}
            for stat in display.stats
        ],
        "兵势": {
            "名称": markdown_literal(momentum.name),
            "上限": momentum.limit,
            "掉层": momentum.decay,
            "分组": [
                {
                    "方式": markdown_literal(group.method),
                    "变化": [
                        {
                            "时机": _weapon_timing_values(change.timing),
                            "变化值": change.amount,
                            "主行动上限": change.per_action,
                            "整场上限": change.per_battle,
                            "有触发上限": bool(change.per_action or change.per_battle),
                            "有两个上限": bool(change.per_action and change.per_battle),
                        }
                        for change in group.changes
                    ],
                }
                for group in momentum.groups
            ],
            "机制行": [
                markdown_literal(line)
                for line in listener_lines(
                    listener_display({"监听": momentum.mechanics}), show_observer=True
                )
            ],
            "档位": [
                {
                    "起始档": display_number(tier.start),
                    "结束档": display_number(tier.end) if tier.end != tier.start else "",
                    "单项": len(tier.effects) == 1,
                    "效果": [
                        {
                            "时机": _weapon_timing_values(tier.timing),
                            "属性派生": effect.kind == "属性",
                            "恢复资源": effect.kind == "恢复",
                            "添加状态": effect.kind == "状态",
                            "追加攻击": effect.kind == "追加",
                            "名称": markdown_literal(effect.name),
                            "数值": effect.value,
                            "攻击次数": effect.count,
                            "层数上限": effect.stack_limit if effect.stack_limit > 1 else 0,
                            "状态属性": [
                                {
                                    "名称": markdown_literal(stat.name),
                                    "数值": stat.value,
                                    "单位": stat.unit,
                                    "有前项": index > 0,
                                }
                                for index, stat in enumerate(effect.attributes)
                            ],
                        }
                        for effect in tier.effects
                    ],
                }
                for tier in momentum.tiers
            ],
        } if momentum is not None else None,
    }


def _card_values(preview: GradePreview) -> dict[str, object]:
    return {
        "品级": markdown_literal(preview.name),
        "倍率": format(preview.multiplier, "g"),
        "属性构成": [
            {"名称": markdown_literal(name), "百分比": display_number(value)}
            for name, value in preview.fields.get("属性构成", {}).items()
        ],
        "器阶": markdown_literal(preview.fields.get("器阶", "")),
        "卡面正文": preview.card_text,
    }


def _reference(identifier: str, name: str) -> dict[str, str]:
    return {"名称": markdown_literal(name), "查看目标": identifier}


def _range(values: object) -> dict[str, object] | None:
    if isinstance(values, Sequence) and not isinstance(values, (str, bytes)) and len(values) == 2:
        return {"下限": values[0], "上限": values[1]}
    return None


def _enemy_values(fields: Mapping[str, object]) -> dict[str, object]:
    race = fields.get("种族")
    swing = fields.get("实力波动")
    swing_range = _range(swing.get("倍率")) if isinstance(swing, Mapping) else None
    drops = fields.get("掉落", {})
    experience = fields.get("交锋所得", {})
    weapon = fields.get("武器")
    return {
        "种族": _reference(race, race) if race else None,
        "性别": markdown_literal(fields.get("性别", "")),
        "境界": markdown_literal(fields.get("境界", "")),
        "等级区间": _range(fields.get("等级")),
        "实力波动": {
            **swing_range,
            "属性": [{"名称": markdown_literal(name)} for name in swing.get("属性", ())],
        } if swing_range is not None else None,
        "灵石": _range(drops.get("灵石")),
        "人物经验": _range(experience.get("人物经验")),
        "武器": {
            "名称": markdown_literal(weapon["名称"]), "攻击": weapon["攻击"],
        } if isinstance(weapon, Mapping) else None,
    }


def _build_values(
    detail: ItemDetail | None, related: Mapping[str, str], *, show_name: bool = True,
) -> dict[str, object] | None:
    if detail is None:
        return None
    fields = detail.fields
    race = fields.get("建议种族")
    return {
        "关联构筑": _reference(detail.item_id, detail.name) if show_name else None,
        "功法": [_reference(item_id, related[item_id]) for item_id in fields.get("功法", ()) if item_id in related],
        "真意": [_reference(item_id, related[item_id]) for item_id in fields.get("真意", ()) if item_id in related],
        "建议种族": _reference(race, related[race]) if race in related else None,
    }


def _companion_values(fields: Mapping[str, object]) -> dict[str, object]:
    identity = fields.get("身份", {})
    relationship = fields.get("结交", {})
    reward = relationship.get("圆满回礼")
    quantity = reward.get("数量") if isinstance(reward, Mapping) else None
    weapon = fields.get("武器", {})
    return {
        "性别": markdown_literal(fields.get("性别", "")),
        "称号": markdown_literal(identity.get("称号", "")),
        "灵植偏好": [
            {"名称": markdown_literal(pool.removeprefix("灵植-"))}
            for pool in relationship.get("灵植池", ())
        ],
        "圆满回礼": isinstance(reward, Mapping),
        "回礼数量": quantity if quantity not in (None, 1) else None,
        "武器": markdown_literal(weapon.get("名称", "")),
    }


def _medicine_values(result: ItemInspectionResult, detail: ItemDetail) -> dict[str, object]:
    effect = detail.fields.get("效果", {})
    kind = effect.get("类型", "")
    target_id = effect.get("目标境界")
    related = {item.item_id: item.name for item in result.related_details}
    source = next(
        (item.name for item in result.related_details if target_id and item.fields.get("下一境界") == target_id),
        "",
    )
    target = related.get(target_id, "")
    prepared = effect.get("战前状态")
    return {
        "用途": [
            {"名称": markdown_literal(name)} for name in (result.use_purposes or (kind,)) if name
        ],
        "使用地点": {
            "名称": markdown_literal(result.use_location),
            "地点参数": result.use_location,
        } if result.use_location else None,
        "突破": {
            "来源": markdown_literal(source),
            "目标": markdown_literal(target),
        } if kind == "境界突破" and target else None,
        "战前状态": {
            "名称": markdown_literal(prepared["名称"]),
            "整场": prepared.get("持续单位") == "整场战斗",
            "行动次数": prepared.get("剩余行动", 0),
        } if prepared else None,
        "补正": {
            "对象": [{"名称": markdown_literal(name)} for name in effect["目标角色"]],
            "来源": markdown_literal(effect["补正来源"]),
            "选择数量": effect["选择数量"],
            "纯突破": effect["只限纯突破节点"],
            "可重复": effect["允许重复补正"],
        } if kind == "突破补正" else None,
        "品级详情": [_medicine_grade(preview, not detail.fields.get("无品级")) for preview in result.grade_previews],
    }


def _signed_attribute(name: str, value: int | float) -> dict[str, object]:
    return {
        "名称": markdown_literal(name),
        "负值": copysign(1, value) < 0,
        "数值": format(abs(value), "g"),
    }


def _medicine_grade(preview: GradePreview, has_grade: bool) -> dict[str, object]:
    effect = preview.fields.get("效果", {})
    recovery = effect.get("恢复百分比")
    return {
        "品级": markdown_literal(preview.name) if has_grade else "",
        "数量": preview.quantity,
        "恢复": {"百分比": display_number(recovery)} if recovery is not None else None,
        "永久属性": [
            _signed_attribute(name, value)
            for name, value in effect.get("永久属性", {}).items()
        ],
        "监听说明": preview.listener_text,
    }


def _injury_values(result: ItemInspectionResult, fields: Mapping[str, object]) -> dict[str, object]:
    state = fields["伤势状态"]
    action_duration = state["持续单位"] == "状态承受者行动"
    return {
        "来源": markdown_literal(fields["来源类别"]),
        "按行动": {"次数": state["剩余行动"]} if action_duration else None,
        "整场": state["持续单位"] == "整场战斗",
        "属性": [
            {
                **_signed_attribute(name, value),
                "百分比": name in result.injury_percent_attributes,
            }
            for name, value in state["属性"].items()
        ],
        "行动限制": [{"名称": markdown_literal(name)} for name in state["行动限制"]],
        "叠加": {"层数上限": fields["叠加"]["层数上限"]},
        "疗伤": {"每层所需轮数": fields["治疗"]["每层所需轮数"]},
    }


def _bloodline_values(result: ItemInspectionResult) -> dict[str, object]:
    bloodline = result.bloodline
    if bloodline is None:
        raise ValueError("查看血脉缺少正式规则")
    fixed = [
        _signed_attribute(name, value)
        for ability in bloodline.abilities if ability["能力"] == "固定属性加成"
        for name, value in ability["属性"].items()
    ]
    percentages = [
        _signed_attribute(ability["属性"], ability["百分比"])
        for ability in bloodline.abilities if ability["能力"] == "百分比加成"
    ]
    return {
        "类别": markdown_literal(bloodline.level),
        "生效区间": [
            {"组": group, "下限": low, "上限": high}
            for group, low, high in bloodline.conditions
        ],
        "可觉醒": bloodline.awake,
        "固定属性": fixed,
        "百分比加成": percentages,
        "觉醒档": [
            {"下限": low, "上限": high, "倍率": f"{factor.normalize():f}"}
            for low, high, factor in result.awakening_tiers
        ],
    }


def baike_action(item_id: str) -> SendAction:
    return SendAction(
        "baike.open", navigation_button_label("百科"), f"{public_page_url('baike')}?q={quote(item_id, safe='')}",
        behavior="link",
    )

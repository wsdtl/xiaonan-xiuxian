"""加载战斗基石与统一时序契约；具体构筑仍在战斗请求中解析。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from plugins.xiuxian.game.core.data import (
    JsonDataService,
    base_resource_names,
    materialize,
    require_mapping,
    resource_cap_attribute,
)
from plugins.xiuxian.game.core.formation import FormationNodeRules

from .attribute_pipeline import base_attribute_names, growth_attribute_names
from .elements import root_elements
from .executors import EXECUTOR_CATEGORIES
from .schema import RuleSchemaValidator

#: 省略目标时沿用调用方提供的当前目标，例如遍历效果已经选出的单位。
DEFAULT_TARGET_SCOPE = "当前目标"

#: 资源名 → `Fighter` 上承载它的字段名。资源条（动画）与战斗原子读写共用这一份。
RESOURCE_FIELDS: Mapping[str, str] = {
    "血气": "health",
    "神魂": "soul",
    "精神": "spirit",
    "护盾": "shield",
}

#: 属性口径：引擎**怎么读**这个属性。基准就是属性自己的 `默认值`
#: （读法见 `models.attribute_ratio`），这张表只声明用法。
#:
#: 这里必须写死在代码里的是「有哪几种口径」，因为引擎按口径分派；**具体某个属性是哪一种**
#: 是内容决定，所以写在 `属性.json` 的 `口径` 字段里。
ATTRIBUTE_CALIBERS: Mapping[str, str] = {
    "数值": "直接参与加减与曲线（攻击、防御、速度、各类上限、神魂上限）",
    "加成": "相对倍率：基准 100 即不增不减，卡面写 120 就是 +20%",
    "倍率": "本身就是倍率：暴击伤害 150 = ×1.5，连击伤害 100 = ×1.0",
    "概率": "百分点概率，0 = 不发生；命中率自己那条是 100 = 必中",
    "减免": "从倍率里减去的百分点，0 = 不减免",
    "比率": "直接当比率用（比例穿透），0 = 不生效",
}

#: 「加成」类只能有 100 这一种基准，「减免 / 比率」类只能有 0 这一种基准。
#: 混用会静默改机制：实测把减免类的基准也补成 100，`伤害减免` 就变成「减 100%」，
#: 1967 场里 1950 场战报变化——这不是等价改写。所以在这里锁死。
_BASELINE_IS_100 = ("加成",)
_BASELINE_IS_ZERO = ("减免", "比率")

#: `时序.事件监听.排序` 的**唯一出处**：数据里那张单子的**先后**，就是战斗核心拼监听排序键的先后。
#: `mechanics.py` 的 `_ListenerSink.add` 照它拼键、`_passive_listener_entries` 照它按位次重拼
#: （下标由这张单子算出来，不写字面量），所以**加减字段时只改这一处、另一处跟着走**。
#:
#: 这里按**顺序逐字**校验，不只是比集合：顺序错了不会抛错，只会静默换掉结算先后——同一事件上
#: 两个监听谁先结算决定结果（见 `规则/说明.md` 的「监听优先级」），所以必须在启动期就挡住。
EVENT_LISTENER_SORT_ORDER: tuple[str, ...] = (
    "来源层级升序",
    "监听优先级降序",
    "结算顺序升序",
    "参战位序",
    "装配位序",
    "物品编号",
    "能力序号",
)


class _AllBaseResources(list[str]):
    """加载期把 `true` 摊成的全量基础资源名单；校验只认这个形状。"""


def _expand_blocked_resources(
    action_rules: Mapping[str, Any], data: JsonDataService
) -> None:
    """把 `禁止恢复资源: true` 摊成资源表声明的基础资源名单。

    数据只表达「全部基础资源」，名单仍由 `战斗/定义/资源.json` 的 `基础资源` 派生；
    摊平后运行期只做成员判断。旧资源名名单写法直接报错，只认 `true`。
    """

    if not isinstance(action_rules, Mapping):
        return
    controls = action_rules.get("公共控制")
    if not isinstance(controls, Mapping):
        return
    for kind, definition in controls.items():
        if not isinstance(definition, dict) or "禁止恢复资源" not in definition:
            continue
        if definition["禁止恢复资源"] is not True:
            raise ValueError(
                f"公共控制.{kind}.禁止恢复资源只接受 true;"
                "资源名名单写法已废弃,请改成 true"
            )
        definition["禁止恢复资源"] = _AllBaseResources(
            base_resource_names(data)
        )


def load_battle_foundation(
    data: JsonDataService,
    *,
    formation_rules: FormationNodeRules | None = None,
) -> dict[str, Any]:
    if not data.status().loaded:
        raise RuntimeError("JSON 数据微服务必须先于战斗微服务启动")
    result = materialize(data.dataset("战斗字段定义"))
    rules = materialize(data.dataset("战斗规则"))
    _expand_blocked_resources(rules["行动"], data)
    role_rules = data.dataset("角色规则")
    character_rule = _require_mapping(role_rules.get("人物"), "角色规则.人物")
    cultivation_rule = _require_mapping(
        role_rules.get("修士修炼"), "角色规则.修士修炼"
    )
    result["基础属性"] = list(base_attribute_names(character_rule))
    result["成长基础属性"] = list(
        growth_attribute_names(character_rule, cultivation_rule)
    )
    result.update(
        {
            "伤害规则": rules["伤害"],
            "地形节奏": _terrain_pace(data),
            "行动规则": rules["行动"],
            "时序": rules["时序"],
            "环境规则": rules["环境"],
            "五行": rules["五行"],
            "战场环境": {
                environment_id: materialize(value)
                for environment_id, value in data.entities("战场环境").items()
            },
            "阵法规则": formation_rules,
        }
    )
    _validate_target_branches(data, result)
    validate_battle_foundation(result)
    return result


def _terrain_pace(data: JsonDataService) -> dict[str, Any]:
    """战斗地形节奏：名册只从 `世界/规则/地形通行.json` 派生，不再抄一份裸名表。

    `通行` 为假的行只登记、不参与通行（例：无相境战场环境），不进战斗地形名册。
    """

    values = data.dataset("地形通行规则").get("地形通行")
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        raise ValueError("地形通行必须是字典列表")
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, raw in enumerate(values):
        row = _require_mapping(raw, f"地形通行[{index }]")
        name = str(row.get("地形") or "").strip()
        if not name or name in seen:
            raise ValueError(f"地形通行[{index }]的地形不能为空或重复")
        seen.add(name)
        traversable = row.get("通行")
        if not isinstance(traversable, bool):
            raise ValueError(f"地形通行.{name }.通行必须是布尔值")
        if traversable:
            rows.append({"地形": name})
    return {"地形": rows}


def _is_aoe_target(value: object) -> bool:
    if isinstance(value, str):
        return value in {"全体", "任意", "友方全体"}
    if not isinstance(value, Mapping):
        return False
    return value.get("选择全部") is True or value.get("范围") in {
        "全体",
        "任意",
        "友方全体",
    }


def _walk_nodes(value: object, path: str):
    if isinstance(value, Mapping):
        yield value, path
        for key, child in value.items():
            if isinstance(child, (Mapping, list)):
                yield from _walk_nodes(child, f"{path }.{key }")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            if isinstance(child, (Mapping, list)):
                yield from _walk_nodes(child, f"{path }[{index }]")


def _validate_target_branches(data: JsonDataService, result: Mapping[str, Any]) -> None:
    """启动期硬校验：方向性效果必须有目标分支，只有 AOE 可直接写目标。"""

    abilities = result.get("原子能力")
    if not isinstance(abilities, Mapping):
        raise ValueError("战斗字段定义缺少原子能力")
    effect_abilities = {
        str(name)
        for name, definition in abilities.items()
        if isinstance(definition, Mapping) and definition.get("类别") == "效果"
    }
    values = [record.value for record in data.numbered_entities()]
    values.extend(data.entities("战场环境").values())
    for root_index, root in enumerate(values):
        for node, path in _walk_nodes(root, f"战斗内容[{root_index }]"):
            ability = node.get("能力")
            if not isinstance(ability, str) or ability not in effect_abilities:
                continue
            target = node.get("目标")
            branch = node.get("目标分支")
            if branch is not None:
                if target is not None:
                    raise ValueError(f"{path }:目标与目标分支不能同时存在")
                if not isinstance(branch, Mapping):
                    raise ValueError(f"{path }.目标分支必须是对象")
                mode = str(branch.get("方式") or "顺序")
                if mode not in {"顺序", "权重"}:
                    raise ValueError(f"{path }.目标分支.方式不合法:{mode }")
                branches = branch.get("分支")
                if not isinstance(branches, list) or not branches:
                    raise ValueError(f"{path }.目标分支.分支必须是非空列表")
                for index, item in enumerate(branches):
                    if not isinstance(item, Mapping):
                        raise ValueError(f"{path }.目标分支.分支[{index }]必须是对象")
                    if "强度" in item:
                        raise ValueError(f"{path }.目标分支.分支[{index }]不能再写强度")
                    if _is_aoe_target(item.get("目标")):
                        raise ValueError(f"{path }.目标分支.分支[{index }]不能是 AOE")
                    if not isinstance(item.get("目标"), Mapping):
                        raise ValueError(
                            f"{path }.目标分支.分支[{index }].目标必须是对象"
                        )
                continue
            if _is_aoe_target(target):
                continue
            raise ValueError(
                f"{path }:方向性效果必须显式写目标分支,AOE 才允许直接写目标"
            )


def validate_control_status_parameters(
    definition: Mapping[str, Any], controls: Mapping[str, Any],
) -> None:
    kind = str(definition.get("控制类型") or "")
    rule = controls.get(kind)
    if rule is None or rule.get("即时"):
        raise ValueError(f"未知持续控制类型:{kind}")
    allowed_attributes = set(rule.get("属性", ()))
    if allowed_attributes and not (definition.get("属性") or definition.get("效果")):
        raise ValueError(f"公共控制{kind}必须填写负面属性参数")
    for field in ("属性", "效果"):
        values = definition.get(field, {})
        if not isinstance(values, Mapping) or set(values) - allowed_attributes or any(
            isinstance(value, bool) or not isinstance(value, (int, float)) or not value < 0
            for value in values.values()
        ):
            raise ValueError(f"公共控制{kind}只能携带自身的负面属性参数")


class _ControlStatusNameValidator(RuleSchemaValidator):
    """控制状态只写 `控制类型` 时，校验期以它作为 `名称` 交给旧字段契约。"""

    def __init__(self, *, controls: Mapping[str, Any], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._controls = controls

    def validate_node(self, raw_node: Any, path: str, **kwargs: Any) -> None:
        if isinstance(raw_node, Mapping) and raw_node.get("能力") == "添加状态":
            status = raw_node.get("状态")
            if isinstance(status, Mapping):
                name = str(status.get("名称") or "").strip()
                control_type = str(status.get("控制类型") or "").strip()
                if name and control_type:
                    raise ValueError(
                        f"{path}.状态.控制状态只写控制类型,名称为旧写法"
                    )
                if control_type and not name:
                    try:
                        validate_control_status_parameters(status, self._controls)
                    except ValueError as exc:
                        raise ValueError(f"{path}.状态:{exc}") from exc
                    raw_node = {
                        **raw_node,
                        "状态": {**status, "名称": control_type},
                    }
        super().validate_node(raw_node, path, **kwargs)


def rule_validator(
    value: Mapping[str, Any],
    *,
    action_rules: Mapping[str, Any],
    five_elements: Mapping[str, Any] | None = None,
) -> RuleSchemaValidator:
    """按战斗定义装配一份能力节点校验器；构筑与定义共用同一份词汇表。

    属性构成的允许集合来自 `战斗/规则/五行.json` 的 `属性集合`（含无相）；
    根性由 `属性集合` 去掉 `中性属性` 得到，由 `elements.root_elements` 单独取，
    两者不是同一张集合。
    """

    declared = (
        five_elements
        if five_elements is not None
        else _require_mapping(value.get("五行"), "五行")
    )
    elements = _strings(
        _require_mapping(declared, "五行").get("属性集合"), "五行.属性集合"
    )
    return _ControlStatusNameValidator(
        controls=_require_mapping(action_rules.get("公共控制"), "行动规则.公共控制"),
        abilities=_require_mapping(value.get("原子能力"), "原子能力"),
        executor_categories=EXECUTOR_CATEGORIES,
        attributes=_require_mapping(value.get("属性"), "属性"),
        resources=_require_mapping(value.get("资源"), "资源"),
        events=_require_mapping(value.get("事件"), "事件"),
        elements=elements,
    )


def _validate_event_tags(value: Mapping[str, Any]) -> None:
    """战斗标签只有事件标签一种：词表存在，实际值必须登记，旧 `标签` 字段不许出现。"""

    registry = _require_mapping(value.get("事件标签"), "事件标签")
    if not registry:
        raise ValueError("事件标签词表不能为空")
    for tag, description in registry.items():
        if not str(tag).strip() or not str(description).strip():
            raise ValueError("事件标签词表必须是非空键值")

    def visit(node: object, path: str) -> None:
        if isinstance(node, Mapping):
            for key, child in node.items():
                child_path = f"{path }.{key }" if path else str(key)
                if key == "标签":
                    raise ValueError(
                        f"{child_path }:战斗标签只允许事件标签,禁止旧标签字段"
                    )
                if key == "事件标签" and not isinstance(child, Mapping):
                    if not isinstance(child, (list, tuple)):
                        raise ValueError(f"{child_path }:事件标签必须是数组")
                    for item in child:
                        if str(item) not in registry:
                            raise ValueError(f"{child_path }:未登记的事件标签 {item }")
                visit(child, child_path)
        elif isinstance(node, (list, tuple)):
            for index, child in enumerate(node):
                visit(child, f"{path }[{index }]")

    visit(value, "")


def validate_battle_foundation(
    value: Mapping[str, Any],
) -> None:
    abilities = _require_mapping(value.get("原子能力"), "原子能力")
    events = _require_mapping(value.get("事件"), "事件")
    attributes = _require_mapping(value.get("属性"), "属性")
    _validate_attribute_definitions(attributes)
    resources = _require_mapping(value.get("资源"), "资源")
    action_rules = _require_mapping(value.get("行动规则"), "行动规则")
    timing = _require_mapping(value.get("时序"), "时序")
    damage_rules = _require_mapping(value.get("伤害规则"), "伤害规则")
    environments = _require_mapping(value.get("战场环境") or {}, "战场环境")
    formation_rules = value.get("阵法规则")
    environment_rules = _require_mapping(value.get("环境规则"), "环境规则")
    five_elements = _require_mapping(value.get("五行"), "五行")
    _validate_five_elements(five_elements)
    _validate_base_attributes(value)
    _validate_action_rules(action_rules, attributes, resources)
    _validate_timing(timing)
    _validate_damage_rules(damage_rules)
    _validate_environment_rules(environment_rules, events)
    for name, raw in events.items():
        definition = _require_mapping(raw, f"事件.{name }")
        unknown = set(definition) - {"携带事实", "可修改"}
        if unknown:
            raise ValueError(
                f"事件.{name }存在未知字段:{','.join (sorted (unknown ))}"
            )
        facts = _strings(definition.get("携带事实"), f"事件.{name }.携带事实")
        mutable = _strings(definition.get("可修改"), f"事件.{name }.可修改")
        if not set(mutable) <= {"当前数值", "目标", "事件标签", "取消", "类型"}:
            raise ValueError(f"事件.{name }.可修改包含核心不认识的操作")
        if len(facts) != len(set(facts)) or len(mutable) != len(set(mutable)):
            raise ValueError(f"事件.{name }的事实或修改项不能重复")
        if "类型" in mutable and name not in {"恢复前", "获得护盾前", "资源恢复前"}:
            raise ValueError(f"事件.{name }没有可转化的共同结算语义")
    _validate_event_tags(value)
    validator = rule_validator(value, action_rules=action_rules)
    validator.validate_definitions("战斗定义.原子能力")
    _validate_battle_environments(environments, validator)
    if not isinstance(formation_rules, FormationNodeRules):
        raise TypeError("战斗核心缺少阵法节点运行契约")
    _validate_formation_node_rules(formation_rules)
    declared = {
        str(definition.get("执行器") or "") for definition in abilities.values()
    }
    missing = set(EXECUTOR_CATEGORIES) - declared
    if missing:
        raise ValueError(f"执行器没有原子能力声明:{','.join (sorted (missing ))}")


def _validate_attribute_definitions(attributes: Mapping[str, Any]) -> None:
    """每个属性必须声明它怎么被读，且基准与口径相符。

    这是「补上缺失定义」的那一条：改动前属性的读法只存在于调用点的 `1 + …` / `- …` 里，
    同一张表要对着代码看才知道「伤害加成 20」是 +20% 还是「设成 20%」。
    """

    for name, raw in attributes.items():
        path = f"属性.{name }"
        definition = _require_mapping(raw, path)
        unknown = set(definition) - {
            "默认值",
            "单位",
            "最小单位",
            "最低值",
            "最高值",
            "显示",
            "口径",
            "说明",
        }
        if unknown:
            raise ValueError(f"{path }存在未知字段:{','.join (sorted (unknown ))}")
        for field in ("默认值", "最低值", "最高值", "口径"):
            if field not in definition:
                raise ValueError(f"{path }缺少字段:{field }")
        caliber = str(definition["口径"] or "")
        if caliber not in ATTRIBUTE_CALIBERS:
            raise ValueError(
                f"{path }.口径未登记:{caliber or '<空>'};"
                f"可选 {','.join (ATTRIBUTE_CALIBERS )}"
            )
        default = float(definition["默认值"])
        if caliber in _BASELINE_IS_100 and default != 100.0:
            raise ValueError(
                f"{path }是{caliber }口径,基准必须是 100,当前 {default :g}"
            )
        if caliber in _BASELINE_IS_ZERO and default != 0.0:
            raise ValueError(
                f"{path }是{caliber }口径,基准必须是 0,当前 {default :g}"
            )
        if not float(definition["最低值"]) <= default <= float(definition["最高值"]):
            raise ValueError(
                f"{path }的默认值 {default :g} 不在上下限 "
                f"{float (definition ['最低值']):g}~{float (definition ['最高值']):g} 内"
            )


def _validate_battle_environments(
    environments: Mapping[str, Any],
    validator: RuleSchemaValidator,
) -> None:
    if not environments:
        raise ValueError("战场环境不能为空")
    names: set[str] = set()
    for environment_id, raw in environments.items():
        path = f"战场环境[{environment_id }]"
        environment = _require_mapping(raw, path)
        unknown = set(environment) - {"编号", "名称", "说明", "阶段"}
        if unknown:
            raise ValueError(f"{path }存在未知字段:{','.join (sorted (unknown ))}")
        if str(environment.get("编号") or "") != environment_id:
            raise ValueError(f"{path }.编号与数据索引不一致")
        name = str(environment.get("名称") or "").strip()
        if not name or name in names:
            raise ValueError(f"战场环境名称为空或重复:{name or '<空>'}")
        names.add(name)
        stages = environment.get("阶段")
        if not isinstance(stages, list) or not stages:
            raise ValueError(f"{path }.阶段必须是非空数组")
        previous = -1.0
        stage_names: set[str] = set()
        for index, raw_stage in enumerate(stages):
            stage_path = f"{path }.阶段[{index }]"
            stage = _require_mapping(raw_stage, stage_path)
            unknown = set(stage) - {
                "名称",
                "起始承伤比例",
                "入阶能力",
                "常驻能力",
            }
            if unknown:
                raise ValueError(
                    f"{stage_path }存在未知字段:{','.join (sorted (unknown ))}"
                )

            stage_name = str(stage.get("名称") or "").strip()
            if not stage_name or stage_name in stage_names:
                raise ValueError(f"{stage_path }.名称为空或重复")
            stage_names.add(stage_name)
            threshold = stage.get("起始承伤比例")
            if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
                raise TypeError(f"{stage_path }.起始承伤比例必须是数字")
            threshold = float(threshold)
            if (
                threshold < 0
                or (index == 0 and threshold != 0)
                or threshold <= previous
            ):
                raise ValueError(f"{stage_path }.起始承伤比例必须从 0 严格递增")
            previous = threshold
            entries = stage.get("入阶能力")
            listeners = stage.get("常驻能力")
            if not isinstance(entries, list) or not isinstance(listeners, list):
                raise TypeError(f"{stage_path }的能力必须使用数组")
            for ability_index, node in enumerate(entries):
                validator.validate_node(
                    node,
                    f"{stage_path }.入阶能力[{ability_index }]",
                    allowed_categories={"组合", "引用", "效果"},
                )
                _validate_neutral_environment_node(
                    node, f"{stage_path }.入阶能力[{ability_index }]"
                )
            for ability_index, node in enumerate(listeners):
                validator.validate_node(
                    node,
                    f"{stage_path }.常驻能力[{ability_index }]",
                    allowed_abilities={"监听事件"},
                )
                _validate_neutral_environment_node(
                    node, f"{stage_path }.常驻能力[{ability_index }]"
                )


def _validate_base_attributes(value: Mapping[str, Any]) -> None:
    """六项基础属性与成长项都来自角色数据；成长项必须是基础属性的真子集。"""

    base = _strings(value.get("基础属性"), "基础属性")
    growth = _strings(value.get("成长基础属性"), "成长基础属性")
    if len(set(base)) != len(base) or len(set(growth)) != len(growth):
        raise ValueError("基础属性不能重复")
    if not set(growth) < set(base):
        raise ValueError("成长基础属性必须是基础属性的真子集")


def _validate_five_elements(value: Mapping[str, Any]) -> None:
    """校验五行规则的显式词汇表：属性集合、中性属性与两张关系表。"""

    expected = {
        "属性集合",
        "中性属性",
        "根性字段",
        "效果字段",
        "根性来源",
        "无相规则",
        "相生",
        "相克",
        "倍率",
        "根性倍率",
        "团队协同",
        "根性生成",
        "实体属性",
    }
    unknown = set(value) - expected
    missing = expected - set(value)
    if unknown or missing:
        details = []
        if missing:
            details.append("缺少字段 " + "、".join(sorted(missing)))
        if unknown:
            details.append("未知字段 " + "、".join(sorted(unknown)))
        raise ValueError("五行规则" + ";".join(details))
    elements = _strings(value["属性集合"], "五行.属性集合")
    if len(set(elements)) != len(elements):
        raise ValueError("五行.属性集合不能重复")
    root_names = root_elements(value)
    if value["根性字段"] != "五行根性" or value["效果字段"] != "属性构成":
        raise ValueError("五行字段名称不符合统一契约")
    if value["根性来源"] != ["人物", "道侣实例", "灵兽", "敌方修士"]:
        raise ValueError("五行根性来源必须覆盖人物,道侣实例,灵兽和敌方修士")
    if value["无相规则"] != "固定中性":
        raise ValueError("无相规则不符合统一契约")
    _validate_relation_pairs(value["相生"], "相生", root_names)
    _validate_relation_pairs(value["相克"], "相克", root_names)
    multipliers = _require_mapping(value["倍率"], "五行.倍率")
    for name in ("相生", "相克", "被克", "同属性", "无关", "无相", "团队相生"):
        if not isinstance(multipliers.get(name), (int, float)):
            raise TypeError(f"五行.倍率.{name }必须是数字")
    root_multipliers = _require_mapping(value["根性倍率"], "五行.根性倍率")
    if any(
        not isinstance(root_multipliers.get(name), (int, float))
        for name in ("基准", "每点修正", "最低", "最高")
    ):
        raise ValueError("五行.根性倍率字段不完整")
    generation = _require_mapping(value["根性生成"], "五行.根性生成")
    if generation.get("算法") != "主次定值" or generation.get("总和") != 100:
        raise ValueError("五行根性生成规则不符合统一契约")
    entity = _require_mapping(value["实体属性"], "五行.实体属性")
    if entity.get("字段") != "属性构成" or entity.get("来源类别") != [
        "功法",
        "真意",
        "器律",
    ]:
        raise ValueError("五行实体属性规则不符合统一契约")


def _validate_relation_pairs(
    value: Any, label: str, allowed: tuple[str, ...]
) -> None:
    if not isinstance(value, list) or len(value) != len(allowed):
        raise ValueError(f"五行.{label}必须有{len(allowed)}条关系")
    pairs = set()
    for index, raw in enumerate(value):
        item = _require_mapping(raw, f"五行.{label}[{index}]")
        if set(item) != {"来源", "目标"}:
            raise ValueError(f"五行.{label}[{index}]字段不完整")
        pair = (str(item["来源"]), str(item["目标"]))
        if pair[0] not in allowed or pair[1] not in allowed or pair[0] == pair[1]:
            raise ValueError(f"五行.{label}[{index}]必须引用两个不同的根性")
        pairs.add(pair)
    if len(pairs) != len(allowed):
        raise ValueError(f"五行.{label}不能重复")


def _validate_formation_node_rules(value: FormationNodeRules) -> None:
    if (
        not value.enemy_formation_first
        or value.target_count_field != "节点"
        or value.target_sort != ("参战位序",)
        or value.impact_distribution != "均分"
        or not value.unique_targets
        or value.minimum_targets < 1
    ):
        raise ValueError("阵法节点运行契约不受战斗核心支持")


def _validate_neutral_environment_node(value: Any, path: str) -> None:
    forbidden_scopes = {"自身", "己方", "敌方", "关联对象", "主人", "控制者"}
    forbidden_sources = {"自身属性", "效果来源属性"}

    def visit(current: Any, current_path: str) -> None:
        if isinstance(current, Mapping):
            if (
                current.get("能力") == "选择目标"
                and current.get("范围") in forbidden_scopes
            ):
                raise ValueError(f"{current_path }使用了有阵营归属的环境目标")
            if current.get("能力") == "读取数值":
                source = str(current.get("来源") or "")
                if source in forbidden_sources or source.startswith(
                    ("自身当前", "自身已损失")
                ):
                    raise ValueError(f"{current_path }读取了中立环境不存在的自身数值")
            for key, nested in current.items():
                visit(nested, f"{current_path }.{key }")
        elif isinstance(current, list):
            for index, nested in enumerate(current):
                visit(nested, f"{current_path }[{index }]")

    visit(value, path)


def _validate_environment_rules(
    value: Mapping[str, Any],
    events: Mapping[str, Any],
) -> None:
    expected = {
        "秘境默认环境",
        "地表环境来源",
        "承载基准",
        "承伤事件",
        "承伤数值",
        "排除来源身份",
        "阶段方式",
    }
    if set(value) != expected:
        raise ValueError("环境规则字段必须完整且不能包含额外字段")
    if value.get("地表环境来源") != {
        "数据集": "地形分区",
        "坐标字段": "坐标带",
        "环境字段": "地形",
    }:
        raise ValueError("当前地表环境必须由独立地形分区数据集按坐标确定")
    if value.get("承载基准") != ["血气上限"]:
        raise ValueError("战场环境承载基准只能使用正式参战者血气上限")
    event = str(value.get("承伤事件") or "")
    fact = str(value.get("承伤数值") or "")
    event_definition = _require_mapping(
        events.get(event), f"环境规则.承伤事件.{event }"
    )
    if fact not in event_definition.get("携带事实", ()):
        raise ValueError("环境规则引用的承伤事件没有携带承伤数值")
    if value.get("排除来源身份") != ["战场环境"]:
        raise ValueError("环境伤害必须排除战场环境自身")
    if value.get("阶段方式") != "替换":
        raise ValueError("战场环境阶段必须使用替换制")


def _validate_action_rules(
    value: Mapping[str, Any],
    attributes: Mapping[str, Any],
    resources: Mapping[str, Any],
) -> None:
    """校验资源执行契约；缺失字段直接拒绝。

    资源上限、恢复事件及加成属性由 `资源.json` 声明。`加成属性` 留空表示不做基准缩放；护盾强度的默认值为 100。
    """

    required = ("恢复前事件", "恢复后事件", "卡牌加成属性", "受疗加成属性")
    for resource_name, raw in resources.items():
        entry = _require_mapping(raw, f"资源.{resource_name }")
        absent = [
            field for field in required if not str(entry.get(field) or "").strip()
        ]
        if absent:
            raise ValueError(f"资源.{resource_name }缺少字段:{','.join (absent )}")
        # `上限属性` 只经数据核心的 helper 读，字段名改动只改那一处。
        cap_attribute = resource_cap_attribute(entry)
        if not cap_attribute:
            raise ValueError(f"资源.{resource_name }缺少字段:上限属性")
        if cap_attribute not in attributes:
            raise ValueError(
                f"资源.{resource_name }.上限属性引用未知属性:{cap_attribute}"
            )
            # 可选字段：写了就必须引用已登记属性；留空表示不参与那一层。
        for field in ("加成属性", "卡牌加成属性", "受疗加成属性"):
            referenced = str(entry.get(field) or "")
            if referenced and referenced not in attributes:
                raise ValueError(
                    f"资源.{resource_name }.{field }引用未知属性:{referenced }"
                )

    expected = {
        "标准速度",
        "技能冷却",
        "每次主行动最多追加攻击",
        "事件链深度上限",
        "能力链深度上限",
        "触发技能嵌套上限",
        "主动技能轮转",
        "被动技能结算",
        "公共控制",
    }
    unknown = set(value) - expected
    missing = expected - set(value)
    if unknown or missing:
        details = []
        if unknown:
            details.append("未知字段 " + "、".join(sorted(unknown)))
        if missing:
            details.append("缺少字段 " + "、".join(sorted(missing)))
        raise ValueError("行动规则" + ";".join(details))
    controls = _require_mapping(value["公共控制"], "行动规则.公共控制")
    if not controls:
        raise ValueError("公共控制不能为空")
    for kind, raw in controls.items():
        definition = _require_mapping(raw, f"公共控制.{kind}")
        allowed = {"名称", "说明", "行动限制", "受伤解除", "强制行动", "目标范围",
                   "优先级", "属性", "禁止恢复资源", "即时", "韧性削减强度"}
        # 表键就是控制名称：名称可省略；写了必须与键一致。
        if set(definition) - allowed or not definition.get("说明"):
            raise ValueError(f"公共控制.{kind}字段或名称非法")
        if "名称" in definition and definition["名称"] != kind:
            raise ValueError(f"公共控制.{kind}字段或名称非法")
        if set(definition.get("行动限制", ())) - {"技能", "普通攻击", "使用丹药", "行动"}:
            raise ValueError(f"公共控制.{kind}行动限制非法")
        if definition.get("强制行动") and (
            definition["强制行动"] != "普通攻击"
            or definition.get("目标范围") not in {"己方", "全体"}
        ):
            raise ValueError(f"公共控制.{kind}意图规则非法")
        if set(definition.get("属性", ())) - set(attributes):
            raise ValueError(f"公共控制.{kind}引用未知属性")
        # `true` 是唯一写法，加载期已摊成全量基础资源名单；直接调用校验
        # （测试或外部装配）时也接受它，名单同由资源表派生。普通名单一律拒绝。
        blocked = definition.get("禁止恢复资源")
        if blocked is True or blocked is None:
            pass
        elif isinstance(blocked, _AllBaseResources):
            pass
        else:
            raise ValueError(
                f"公共控制.{kind}.禁止恢复资源只接受 true;"
                "资源名名单写法已废弃,请改成 true"
            )
    _positive_number(value["标准速度"], "行动规则.标准速度")
    for name in (
        "每次主行动最多追加攻击",
        "事件链深度上限",
        "能力链深度上限",
        "触发技能嵌套上限",
    ):
        if (
            isinstance(value[name], bool)
            or not isinstance(value[name], int)
            or value[name] <= 0
        ):
            raise ValueError(f"行动规则.{name }必须是正整数")
    cooldown = _require_mapping(value["技能冷却"], "行动规则.技能冷却")
    if set(cooldown) != {"计量单位", "推进", "余数处理"}:
        raise ValueError("行动规则.技能冷却字段必须完整")
    advance = _require_mapping(cooldown["推进"], "行动规则.技能冷却.推进")
    if (
        cooldown["计量单位"] != "自身行动"
        or advance != {"事件": "行动开始", "阶段": "技能选择前", "每次减少": 1}
        or cooldown["余数处理"] != "向上取整"
    ):
        raise ValueError("行动规则.技能冷却必须明确使用自身行动推进")
    rotation = _require_mapping(value["主动技能轮转"], "行动规则.主动技能轮转")
    if set(rotation) != {"排序", "游标"}:
        raise ValueError("行动规则.主动技能轮转必须明确同序技能的稳定轮转方式")
    rotation_order = _strings(rotation["排序"], "行动规则.主动技能轮转.排序")
    if (
        set(rotation_order) != {"释放顺序", "装配位序", "物品编号", "能力序号"}
        or len(rotation_order) != 4
    ):
        raise ValueError("行动规则.主动技能轮转.排序必须完整且不可重复")
    cursor = _require_mapping(rotation["游标"], "行动规则.主动技能轮转.游标")
    if cursor != {"查找方式": "循环正序", "发动后偏移": 1, "无可用行动": "普通攻击"}:
        raise ValueError("行动规则.主动技能轮转包含核心无法执行的方式")
    passive_order = _require_mapping(value["被动技能结算"], "行动规则.被动技能结算")
    if set(passive_order) != {"排序"}:
        raise ValueError("行动规则.被动技能结算必须明确同序监听的稳定裁决顺序")
    passive_fields = _strings(passive_order["排序"], "行动规则.被动技能结算.排序")
    if (
        set(passive_fields)
        != {
            "监听优先级降序",
            "结算顺序升序",
            "参战位序",
            "装配位序",
            "物品编号",
            "能力序号",
        }
        or len(passive_fields) != 6
    ):
        raise ValueError("行动规则.被动技能结算.排序必须完整且不可重复")


def _validate_timing(value: Mapping[str, Any]) -> None:
    expected = {"来源层级", "主动技能", "事件监听", "阵法轮转"}
    if set(value) != expected:
        raise ValueError("时序字段必须完整且不能包含额外字段")
    layers = value["来源层级"]
    if not isinstance(layers, list) or not layers:
        raise TypeError("时序.来源层级必须是非空数组")
    seen_sources: set[str] = set()
    seen_orders: set[int] = set()
    for index, raw in enumerate(layers):
        entry = _require_mapping(raw, f"时序.来源层级[{index }]")
        if set(entry) != {"来源", "序位"}:
            raise ValueError(f"时序.来源层级[{index }]字段必须是来源和序位")
        source = str(entry.get("来源") or "").strip()
        order = entry.get("序位")
        if not source or source in seen_sources:
            raise ValueError("时序来源层级的来源不能为空且不可重复")
        if (
            isinstance(order, bool)
            or not isinstance(order, int)
            or order < 0
            or order in seen_orders
        ):
            raise ValueError("时序来源层级的序位必须是非负且不可重复的整数")
        seen_sources.add(source)
        seen_orders.add(order)
    active = _require_mapping(value["主动技能"], "时序.主动技能")
    if set(active) != {"执行时点", "排序"}:
        raise ValueError("时序.主动技能字段必须完整")
    if active["执行时点"] != {"事件": "行动决策后", "阶段": "事件完成后"}:
        raise ValueError("主动技能必须在行动决策完成后执行")
    active_order = _strings(active["排序"], "时序.主动技能.排序")
    if (
        set(active_order)
        != {"释放顺序", "来源层级升序", "装配位序", "物品编号", "能力序号"}
        or len(active_order) != 5
    ):
        raise ValueError("时序.主动技能.排序必须完整且不可重复")
    listener = _require_mapping(value["事件监听"], "时序.事件监听")
    listener_expected = {"执行时点", "排序", "监听快照", "新增监听", "递归", "事件转化"}
    if set(listener) != listener_expected:
        raise ValueError("时序.事件监听字段必须完整")
    if listener["执行时点"] != {"阶段": "事件创建后", "截止": "事件事实提交前"}:
        raise ValueError("事件监听必须在事实提交前执行")
    if listener["监听快照"] != {"固定": True, "时点": "事件创建"}:
        raise ValueError("事件监听必须使用事件创建时的固定快照")
    if listener["新增监听"] != {"生效延迟事件数": 1}:
        raise ValueError("新增监听必须从下一个事件开始生效")
    if listener["递归"] != {"同一监听": "跳过"}:
        raise ValueError("同一监听在当前触发链中必须跳过递归")
    if listener["事件转化"] != {"原事件提交后": True, "新事件链": True}:
        raise ValueError("事件转化必须在原事件提交后开启新事件链")
    listener_order = _strings(listener["排序"], "时序.事件监听.排序")
    if listener_order != EVENT_LISTENER_SORT_ORDER:
        raise ValueError(
            "时序.事件监听.排序必须与战斗核心拼排序键的先后逐字一致"
            f"(期望 {' -> '.join (EVENT_LISTENER_SORT_ORDER )},实为 {' -> '.join (listener_order )});"
            "加减字段时改 `foundation.EVENT_LISTENER_SORT_ORDER`,`mechanics.py` 的键布局要跟着改"
        )
    formation = _require_mapping(value["阵法轮转"], "时序.阵法轮转")
    if set(formation) != {"执行时点", "双方结算", "冲击判定", "排序", "基准周期"}:
        raise ValueError("时序.阵法轮转字段必须完整")
        # 基准周期由传导与阶段倍率缩放，取自时序规则。
    _require_positive_int(formation["基准周期"], "时序.阵法轮转.基准周期")
    if formation["执行时点"] != {"事件": "行动结束", "阶段": "事件完成后"}:
        raise ValueError("阵法必须在行动结束事件完成后轮转")
    if formation["双方结算"] != {
        "读取快照": "每座结算时的当前战场", "提交方式": "稳定顺序逐座",
        "发动前复核": "阵基未崩解且主人编组至少一名主战者存活",
    }:
        raise ValueError("阵法必须逐座读取当前战场,复核阵基和主人后按稳定顺序提交")
    if formation["冲击判定"] != {
        "跳过": ["暴击", "命中", "闪避", "格挡", "防御", "环境承伤"]
    }:
        raise ValueError("阵法冲击判定规则不受战斗核心支持")
    formation_order = _strings(formation["排序"], "时序.阵法轮转.排序")
    if formation_order != ("阵营序位", "方位序位", "阵法编号"):
        raise ValueError("时序.阵法轮转.排序必须使用阵营序位,方位序位,阵法编号")


def _validate_damage_rules(value: Mapping[str, Any]) -> None:
    expected = {
        "基础命中率",
        "最低命中率",
        "最高命中率",
        "最高暴击倍率",
        "最高伤害倍率",
        "防御常数",
        "最低伤害",
        "输出倍率",
    }
    unknown = set(value) - expected
    missing = expected - set(value)
    if unknown or missing:
        raise ValueError(
            "伤害规则字段不完整:"
            + ("未知 " + ",".join(sorted(unknown)) if unknown else "")
            + (";" if unknown and missing else "")
            + ("缺少 " + ",".join(sorted(missing)) if missing else "")
        )
    for name, number in value.items():
        _positive_number(number, f"伤害规则.{name }", allow_zero=name != "防御常数")
    if not value["最低命中率"] <= value["基础命中率"] <= value["最高命中率"]:
        raise ValueError("伤害规则命中率必须满足最低值 <= 基础值 <= 最高值")


def _positive_number(value: Any, path: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{path }必须是数字")
    result = float(value)
    if result < 0 or (result == 0 and not allow_zero):
        raise ValueError(f"{path }必须{'非负'if allow_zero else '大于零'}")
    return result


def _require_positive_int(value: Any, path: str) -> int:
    """正整数校验。`bool` 是 `int` 的子类，必须显式排除。"""

    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{path }必须是整数")
    if value <= 0:
        raise ValueError(f"{path }必须大于零")
    return value


def _require_mapping(value: Any, path: str) -> Mapping[str, Any]:
    return require_mapping(value, path, error=TypeError)


def _strings(value: Any, path: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise ValueError(f"{path }必须是非空字符串数组")
    return tuple(value)

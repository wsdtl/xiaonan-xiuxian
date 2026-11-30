"""两类修行卡各自的契约。

功法走完整战斗循环，真意只承载被动规律；器律是武器孔位上的装备，
不参与这两类卡的形状校验。

双份边界：本注释 + 文档/设计/战斗构筑与兵势边界.md。
功法 = 主动技能 + 基础属性固定加成；真意 = 全被动。
（字段口径：功法 = 主动技能 + 基础固定属性；真意 = 全被动。）
固定属性只允许基础属性：名单由 `人物.json.基础属性` 派生，`固定属性.允许`
缺省即「全部基础属性」，显式空数组才是「一项都不许」。功法固定进入常驻成长值；
真意没有固定属性加成，真意状态只是战斗内效果。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, materialize

from .attribute_pipeline import base_attribute_names
from .foundation import rule_validator
from .schema import RuleSchemaValidator

BUILD_CONTRACT_DATASET = "战斗规则"
BUILD_CONTRACT_NAME = "构筑契约"
BUILD_SECTIONS = ("功法", "真意")


class BuildContractError(ValueError):
    """构筑数据不符合它所属那一类的契约。"""


def load_build_contracts(data: JsonDataService) -> dict[str, Mapping[str, Any]]:
    rules = materialize(data.dataset(BUILD_CONTRACT_DATASET))
    raw = rules.get(BUILD_CONTRACT_NAME)
    if not isinstance(raw, Mapping):
        raise BuildContractError(
            f"战斗规则缺少{BUILD_CONTRACT_NAME };构筑必须按四个方向分别声明"
        )
    declared = set(str(key) for key in raw)
    if declared != set(BUILD_SECTIONS):
        raise BuildContractError(
            "构筑契约必须正好声明功法,真意:" + ",".join(sorted(declared))
        )
    contracts: dict[str, Mapping[str, Any]] = {}
    base_attributes = _base_attributes(data)
    for section in BUILD_SECTIONS:
        contract = raw[section]
        if not isinstance(contract, Mapping):
            raise BuildContractError(f"构筑契约.{section }必须是对象")
        _validate_fixed_attribute_scope(section, contract, base_attributes)
        contracts[section] = contract
    return contracts


def _base_attributes(data: JsonDataService) -> frozenset[str]:
    """基础属性名单的唯一出处：`角色/规则/主体/人物.json` 的 `基础属性` 键。

    构筑契约里 `固定属性.允许` 缺省就摊成这一份，不再各写一份六项名单。
    """

    character_rule = data.dataset("角色规则").get("人物")
    if not isinstance(character_rule, Mapping):
        raise BuildContractError("角色规则.人物必须是对象")
    return frozenset(base_attribute_names(character_rule))


def _validate_fixed_attribute_scope(
    section: str,
    contract: Mapping[str, Any],
    base_attributes: frozenset[str],
) -> None:
    """`固定属性.允许` 缺省表示全部基础属性；写了就必须是它的子集。

    缺省与空数组是两件事：缺省 = 全部基础属性；`[]` = 一项固定属性都不许
    （真意的口径）。
    """

    policy = contract.get("固定属性")
    if policy is None:
        return
    if not isinstance(policy, Mapping):
        raise BuildContractError(f"构筑契约.{section }.固定属性必须是对象")
    raw = policy.get("允许")
    if raw is None:
        return
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise BuildContractError(
            f"构筑契约.{section }.固定属性.允许必须是数组"
        )
    names = tuple(str(item) for item in raw)
    if len(names) != len(set(names)):
        raise BuildContractError(
            f"构筑契约.{section }.固定属性.允许存在重复"
        )
    unknown = sorted(set(names) - base_attributes)
    if unknown:
        raise BuildContractError(
            f"构筑契约.{section }.固定属性.允许不是基础属性:"
            + ",".join(unknown)
        )


def validate_builds(
    data: JsonDataService,
    contracts: Mapping[str, Mapping[str, Any]] | None = None,
    validator: RuleSchemaValidator | None = None,
) -> dict[str, int]:
    """逐类校验构筑实体，返回每类通过的实体数。"""

    if contracts is None:
        contracts = load_build_contracts(data)
    if validator is None:
        validator = rule_validator(
            materialize(data.dataset("战斗字段定义")),
            five_elements=materialize(data.dataset("战斗规则").get("五行")),
        )
    base_attributes = _base_attributes(data)
    counts: dict[str, int] = {}
    weights: dict[int, str] = {}
    for section in BUILD_SECTIONS:
        contract = contracts[section]
        entities = data.entities(section)
        if not entities:
            raise BuildContractError(f"{section }不能为空")
        for content_id, raw in entities.items():
            _validate_build(
                section,
                contract,
                str(content_id),
                materialize(raw),
                validator,
                weights,
                base_attributes,
            )
        counts[section] = len(entities)
    return counts


def validate_build_templates(data: JsonDataService) -> int:
    """启动期校验构筑模板四轴：武器、建议种族、六功法、六真意。"""
    builds = data.entities("构筑")
    if not builds:
        raise BuildContractError("构筑模板不能为空")
    for build_id, raw in builds.items():
        path = f"构筑[{build_id}]"
        if not isinstance(raw, Mapping):
            raise BuildContractError(f"{path}必须是对象")
        weapon_id = str(raw.get("武器") or "").strip()
        race_id = str(raw.get("建议种族") or "").strip()
        if not weapon_id or not race_id:
            raise BuildContractError(f"{path}必须同时声明武器与建议种族")
        try:
            data.entity("武器", weapon_id)
        except JsonDataError as exc:
            raise BuildContractError(f"{path}.武器不存在:{weapon_id}") from exc
        try:
            data.entity("种族", race_id)
        except JsonDataError as exc:
            raise BuildContractError(f"{path}.建议种族不存在:{race_id}") from exc
        for category in ("功法", "真意"):
            values = raw.get(category)
            if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
                raise BuildContractError(f"{path}.{category}必须是数组")
            ids = tuple(str(value).strip() for value in values)
            if len(ids) != 6:
                raise BuildContractError(f"{path}.{category}必须正好 6 条")
            if any(not value for value in ids):
                raise BuildContractError(f"{path}.{category}不能有空编号")
            if len(ids) != len(set(ids)):
                raise BuildContractError(f"{path}.{category}存在重复编号")
            for card_id in ids:
                try:
                    card = data.entity(category, card_id)
                except JsonDataError as exc:
                    raise BuildContractError(
                        f"{path}.{category}引用不存在:{card_id}"
                    ) from exc

    return len(builds)


def _validate_build(
    section: str,
    contract: Mapping[str, Any],
    content_id: str,
    value: Any,
    validator: RuleSchemaValidator,
    weights: dict[int, str],
    base_attributes: frozenset[str],
) -> None:
    path = f"{section }[{content_id }]"
    if not isinstance(value, Mapping):
        raise BuildContractError(f"{path }必须是对象")
        # 字段契约：这一类的字段必须**正好**是契约声明的那些（多一个少一个都拒）。
        # 判定依据在数据里，代码只执行。
    prefix = str(contract.get("编号前缀") or "")
    if prefix and not content_id.startswith(prefix):
        raise BuildContractError(f"{path }编号必须以{prefix }开头")
    expected = tuple(str(field) for field in contract.get("字段") or ())
    optional = set(str(field) for field in contract.get("可选字段") or ())
    if expected:
        actual = set(str(key) for key in value)
        allowed = set(expected) | optional
        missing = sorted(set(expected) - actual)
        unknown = sorted(actual - allowed)
        if missing or unknown:
            details = []
            if missing:
                details.append("缺少 " + "、".join(missing))
            if unknown:
                details.append("多出 " + "、".join(unknown))
            raise BuildContractError(
                f"{path }字段不符合{section }契约:{';'.join (details )}"
            )
            # 只查「能不能显示」：名字和说明为空，这张卡在界面上就是一块空白。
    for field in ("名称", "说明"):
        if not str(value.get(field) or "").strip():
            raise BuildContractError(f"{path }.{field }不能为空")
    if section != "器律":
        _validate_weight(section, contract, path, value, weights)

        # 能力树：只查「能不能解析、事件挂得上」，不查设计模板。
    abilities = value.get("能力")
    if not isinstance(abilities, list) or not abilities:
        raise BuildContractError(f"{path }.能力必须是非空数组")
    for index, node in enumerate(abilities):
        node_path = f"{path }.能力[{index }]"
        if not isinstance(node, Mapping):
            raise BuildContractError(f"{node_path }必须是对象")
        validator.validate_node(node, node_path)
        _validate_event_binding(node, node_path)
    policy = contract.get("固定属性")
    if isinstance(policy, Mapping):
        fixed = [node for node in abilities if node.get("能力") == "固定属性加成"]
        if bool(policy.get("必填")) and not fixed:
            raise BuildContractError(f"{path }.能力必须包含固定属性加成")
        declared = policy.get("允许")
        # 缺省 = 全部基础属性（名单由人物.json 派生）；显式空数组 = 一项都不许。
        allowed = (
            base_attributes
            if declared is None
            else frozenset(str(item) for item in declared)
        )
        forbidden = set(str(value) for value in policy.get("禁止") or ())
        for node in fixed:
            attributes = node.get("属性")
            if not isinstance(attributes, Mapping):
                raise BuildContractError(f"{path }.固定属性必须是属性表")
            names = set(str(key) for key in attributes)
            unknown = sorted(names - allowed)
            if unknown:
                raise BuildContractError(
                    f"{path }.固定属性不被允许:" + ",".join(unknown)
                )
            if forbidden and names & forbidden:
                raise BuildContractError(
                    f"{path }.固定属性被禁止:" + ",".join(sorted(names & forbidden))
                )
    _validate_ability_scope(section, path, value, abilities, contract)


def _walk_nodes(value: Any):
    if isinstance(value, Mapping):
        yield value
        for child in value.values():
            yield from _walk_nodes(child)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for child in value:
            yield from _walk_nodes(child)


def _validate_ability_scope(
    section: str,
    path: str,
    value: Mapping[str, Any],
    abilities: list[Any],
    contract: Mapping[str, Any],
) -> None:
    """功法类型只有 主动/应对；轮询是主动的行动执行方式，不是类型值。"""
    if section == "真意":
        for node in _walk_nodes(abilities):
            if node.get("能力") == "监听事件" and node.get("阵营关系", "自身") not in {"自身", "任意己方"}:
                raise BuildContractError(f"{path }.真意只能观察自身或己方")
        return
    if section != "功法":
        return
    work_types = tuple(
        str(item) for item in contract.get("功法类型选项") or ("主动", "应对")
    )
    mode = str(value.get("功法类型") or work_types[0])
    if mode not in work_types:
        raise BuildContractError(
            f"{path }.功法类型必须是" + "或".join(work_types)
        )
    active = [node for node in abilities if node.get("能力") == "主动技能"]
    passive = [node for node in abilities if node.get("能力") == "被动技能"]
    if mode == "主动":
        if passive:
            raise BuildContractError(f"{path }.主动功法不能带被动监听")
        return
    if not active or not passive:
        raise BuildContractError(f"{path }.应对功法必须同时有主动技能和被动监听")
    if len(active) != 1:
        raise BuildContractError(f"{path }.应对功法只能有一个主动技能")
    skill = active[0]
    if int(skill.get("冷却行动") or 0) <= 0:
        raise BuildContractError(f"{path }.应对功法必须有冷却")
    for node in _walk_nodes(passive):
        if node.get("能力") != "监听事件":
            continue
        if node.get("阵营关系") not in {"任意敌方", "任意己方"}:
            raise BuildContractError(f"{path }.应对只能观察敌方或己方行动")
        triggered = [
            item for item in _walk_nodes(node) if item.get("能力") == "触发技能"
        ]
        if not triggered:
            raise BuildContractError(f"{path }.应对监听必须触发本卡技能")
        for item in triggered:
            selector = item.get("技能")
            if not isinstance(selector, Mapping):
                raise BuildContractError(f"{path }.触发技能必须使用选择技能")
            if str(selector.get("名称") or "") != str(skill.get("名称") or ""):
                raise BuildContractError(f"{path }.应对只能触发本卡主动技能")


def _validate_weight(
    _section: str,
    contract: Mapping[str, Any],
    path: str,
    value: Mapping[str, Any],
    weights: dict[int, str],
) -> None:
    weight = value.get("权重")
    if isinstance(weight, bool) or not isinstance(weight, int) or weight <= 0:
        raise BuildContractError(f"{path }.权重必须是正整数")
    if not bool(contract.get("参与权重唯一")):
        return
    owner = weights.get(weight)
    if owner is not None:
        raise BuildContractError(f"{path }.权重与{owner }重复:{weight }")
    weights[weight] = path


def _validate_event_binding(
    value: Any, path: str, *, damage_event: bool = False
) -> None:
    """遍历对象与数组中的监听节点。

    标量子节点直接跳过；路径用于错误定位。已 materialize 的树使用 dict/list，其他容器通过抽象类型判断。
    """

    if type(value) is dict:
        ability = str(value.get("能力") or "")
        current = damage_event
        if ability == "监听事件":
            current = str(value.get("事件") or "") in {"造成伤害前", "受到致命伤害"}
        if ability == "转移伤害" and not current:
            raise BuildContractError(f"{path }.转移伤害只能在伤害事件监听中执行")
        for key, child in value.items():
            kind = type(child)
            if kind is dict or kind is list:
                _validate_event_binding(child, f"{path }.{key }", damage_event=current)
            elif _holds_nodes(child):
                _validate_event_binding(child, f"{path }.{key }", damage_event=current)
    elif type(value) is list:
        for index, child in enumerate(value):
            kind = type(child)
            if kind is dict or kind is list:
                _validate_event_binding(
                    child, f"{path }[{index }]", damage_event=damage_event
                )
            elif _holds_nodes(child):
                _validate_event_binding(
                    child, f"{path }[{index }]", damage_event=damage_event
                )
    elif isinstance(value, Mapping):
        ability = str(value.get("能力") or "")
        current = damage_event
        if ability == "监听事件":
            current = str(value.get("事件") or "") in {"造成伤害前", "受到致命伤害"}
        if ability == "转移伤害" and not current:
            raise BuildContractError(f"{path }.转移伤害只能在伤害事件监听中执行")
        for key, child in value.items():
            if _holds_nodes(child):
                _validate_event_binding(child, f"{path }.{key }", damage_event=current)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            if _holds_nodes(child):
                _validate_event_binding(
                    child, f"{path }[{index }]", damage_event=damage_event
                )


def _holds_nodes(value: Any) -> bool:
    """这个值还能再往下走一层吗（对象或数组）。

    先按**具体类型**判，落不到具体类型时才退回抽象基类：正式数据里的容器一律是
    `dict`（快照里是 `mappingproxy`）与 `list`，叶子是字符串／数字／布尔／空。
    """

    kind = type(value)
    if kind is dict or kind is list:
        return True
    if kind is str or kind is int or kind is float or kind is bool or value is None:
        return False
    return isinstance(value, (Mapping, list))


__all__ = [
    "BUILD_CONTRACT_DATASET",
    "BUILD_CONTRACT_NAME",
    "BUILD_SECTIONS",
    "BuildContractError",
    "load_build_contracts",
    "validate_build_templates",
    "validate_builds",
]

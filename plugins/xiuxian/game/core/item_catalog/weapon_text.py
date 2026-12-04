"""从正式武器定义提取攻魂系数、属性与兵势事实。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal


def _number(value: object) -> str:
    number = float(value)
    if number == int(number):
        return str(int(number))
    return f"{number:.2f}".rstrip("0").rstrip(".")


def _unit(name: object, attributes: Mapping | None) -> str:
    """单位取自属性定义的「显示/单位」,代码不按名字猜。"""

    if not attributes:
        return ""
    definition = attributes.get(str(name))
    if not isinstance(definition, Mapping):
        return ""
    if str(definition.get("显示") or "") == "百分比":
        return "%"
    if str(definition.get("单位") or "") == "%":
        return "%"
    return ""


def _flatten(effects: Sequence[object]) -> list[Mapping]:
    result: list[Mapping] = []
    for node in effects:
        if not isinstance(node, Mapping):
            continue
        if node.get("能力") == "条件执行":
            result.extend(_flatten(node.get("成立效果") or ()))
        else:
            result.append(node)
    return result


def _threshold(node: Mapping) -> tuple[str, float] | None:
    """监听自身的条件，或条件执行里的第一条数值条件。"""

    candidates = list(node.get("条件") or ())
    for effect in node.get("效果") or ():
        if isinstance(effect, Mapping) and effect.get("能力") == "条件执行":
            candidates.extend(effect.get("条件") or ())
    for condition in candidates:
        if not isinstance(condition, Mapping):
            continue
        if condition.get("能力") != "数值条件":
            continue
        left = condition.get("左值")
        if not isinstance(left, Mapping):
            continue
        if str(left.get("来源") or "") != "构筑计量":
            continue
        return str(condition.get("比较") or ""), float(condition.get("右值") or 0)
    return None


@dataclass(frozen=True)
class MomentumTiming:
    event: str
    status: str = ""


def _momentum_timing(node: Mapping) -> MomentumTiming:
    event = str(node.get("事件") or "")
    if event in {"添加状态后", "移除状态后"}:
        for condition in node.get("条件") or ():
            if (
                isinstance(condition, Mapping)
                and condition.get("能力") == "事件事实条件"
                and condition.get("事实") == "状态"
            ):
                return MomentumTiming(event, str(condition.get("值") or ""))
    return MomentumTiming(event)


@dataclass(frozen=True)
class WeaponStat:
    name: str
    value: str
    unit: str = ""


@dataclass(frozen=True)
class MomentumChange:
    timing: MomentumTiming
    amount: str
    per_action: int
    per_battle: int


@dataclass(frozen=True)
class MomentumGroup:
    method: str
    changes: tuple[MomentumChange, ...]


@dataclass(frozen=True)
class MomentumEffect:
    kind: Literal["属性", "恢复", "状态", "追加"]
    name: str = ""
    value: str = ""
    attributes: tuple[WeaponStat, ...] = ()
    stack_limit: int = 0
    count: str = ""


@dataclass(frozen=True)
class MomentumTier:
    start: float
    end: float
    timing: MomentumTiming
    effects: tuple[MomentumEffect, ...]


@dataclass(frozen=True)
class WeaponMomentum:
    name: str
    limit: int
    decay: int
    groups: tuple[MomentumGroup, ...]
    tiers: tuple[MomentumTier, ...]
    mechanics: tuple[Mapping, ...] = ()
    #: 作者写好的玩家可读路线。`能力` 里的监听如果超出解析器能识别的形态
    #: （带条件、带记录变量、多事件嵌套），会整条落进 `mechanics` 原文兜底，
    #: 卡面就变成一段代码。路线非空时优先显示它，引擎执行仍然只看 `能力`。
    route: tuple[str, ...] = ()


@dataclass(frozen=True)
class WeaponDisplay:
    coefficients: tuple[WeaponStat, ...]
    stats: tuple[WeaponStat, ...]
    momentum: WeaponMomentum | None


def weapon_display(entity: Mapping, attributes: Mapping | None = None) -> WeaponDisplay:
    """按兵势变化与档位组织武器卡面所需的事实。"""

    coefficients = entity.get("攻魂系数") or {}
    stats = entity.get("效果") or {}
    momentum = entity.get("兵势")
    return WeaponDisplay(
        tuple(WeaponStat(str(key), _number(value)) for key, value in coefficients.items())
        if isinstance(coefficients, Mapping) else (),
        tuple(
            WeaponStat(str(key), _number(value), _unit(key, attributes))
            for key, value in stats.items()
        ) if isinstance(stats, Mapping) else (),
        _momentum_display(momentum) if isinstance(momentum, Mapping) and momentum else None,
    )


def _momentum_display(momentum: Mapping) -> WeaponMomentum:
    groups: dict[str, list[MomentumChange]] = {}
    tiers: list[tuple[float, MomentumTiming, tuple[MomentumEffect, ...]]] = []
    bursts: list[tuple[float, MomentumTiming, tuple[MomentumEffect, ...]]] = []
    mechanics: list[Mapping] = []
    for node in momentum.get("能力") or ():
        if not isinstance(node, Mapping):
            continue
        threshold = _threshold(node)
        value = threshold[1] if threshold else 0.0
        effects = _flatten(node.get("效果") or ())
        changes = [effect for effect in effects if effect.get("能力") == "修改构筑计量"]
        if changes and (
            len(effects) != len(changes) or node.get("条件") or node.get("观察角色")
        ):
            mechanics.append(node)
            continue
        if changes:
            for effect in changes:
                method = str(effect.get("方式") or "增加")
                sign = "-" if method == "减少" else "+"
                groups.setdefault(method, []).append(MomentumChange(
                    _momentum_timing(node),
                    sign + _number(effect.get("数值") or 0),
                    int(node.get("每次全场主行动最多触发") or 0),
                    int(node.get("每场战斗最多触发") or 0),
                ))
            continue

        derived = tuple(
            MomentumEffect("属性", str(effect.get("属性")), _number(effect.get("百分比")))
            for effect in effects if effect.get("能力") == "百分比派生"
        )
        if derived:
            tiers.append((value, _momentum_timing(node), derived))
            continue

        granted = tuple(
            _granted_effect(effect)
            for effect in effects if effect.get("能力") in {"添加状态", "恢复资源"}
        )
        if granted:
            tiers.append((value, _momentum_timing(node), granted))
            continue

        for effect in effects:
            if effect.get("能力") == "追加攻击":
                bursts.append((value, _momentum_timing(node), (MomentumEffect(
                    "追加",
                    value=_number(effect.get("威力倍率") or 0),
                    count=_number(effect.get("每次主行动最多追加攻击") or 3),
                ),)))

    # 增加在前、减少在后，组内沿用正式数据顺序。
    changes = tuple(
        MomentumGroup(method, tuple(dict.fromkeys(groups[method])))
        for method in sorted(groups, key=lambda item: item == "减少")
    )
    grouped: list[MomentumTier] = []
    # 相邻且同效果的档位合并，保留原有卡面区间口径。
    for value, timing, effects in sorted(tiers + bursts, key=lambda row: row[0]):
        if grouped:
            last = grouped[-1]
            if last.timing == timing and last.effects == effects and value == last.end + 1:
                grouped[-1] = MomentumTier(last.start, value, timing, effects)
                continue
        grouped.append(MomentumTier(value, value, timing, effects))

    route = tuple(
        str(line).strip()
        for line in (momentum.get("路线") or ())
        if str(line).strip()
    )
    return WeaponMomentum(
        str(momentum.get("计量") or ""),
        int(momentum.get("上限") or 0),
        int(momentum.get("掉层") or 0),
        changes,
        tuple(grouped),
        tuple(mechanics),
        route,
    )


def _granted_effect(effect: Mapping) -> MomentumEffect:
    if effect.get("能力") == "恢复资源":
        return MomentumEffect("恢复", str(effect.get("资源")), _number(effect.get("数值")))
    state = effect.get("状态") or {}
    attributes = state.get("效果") or state.get("属性") or {}
    return MomentumEffect(
        "状态",
        str(state.get("名称")),
        attributes=tuple(WeaponStat(str(key), _number(value), "%") for key, value in attributes.items()),
        stack_limit=int(state.get("层数上限") or 1),
    )

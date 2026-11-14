"""判据 数据-166｜武器设计

域：数据 / 武器
规则来源：兵势 7/8/9 是每把武器自己的收尾，要按角色与武器写；不能所有武器共用一套追击，也不能两把武器触发完全一样。
判什么：已设计武器都有 7/8/9；涨层事件组合两两不同；7/8/9 效果组合两两不同；追击次数≥1、倍率>0；武器自己加的状态不与功法/真意的状态重名。
不判什么：不判具体数值强弱与文案。
覆盖：data/物品/内容/武器/
反例：十一把武器都是「追加 4 击 ×0.9」，或两把武器的兵势涨层完全一样。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence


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


def _threshold(node: Mapping) -> float | None:
    candidates = list(node.get("条件") or ())
    for effect in node.get("效果") or ():
        if isinstance(effect, Mapping) and effect.get("能力") == "条件执行":
            candidates.extend(effect.get("条件") or ())
    for condition in candidates:
        if not isinstance(condition, Mapping):
            continue
        if condition.get("能力") != "数值条件" or condition.get("比较") != "等于":
            continue
        left = condition.get("左值")
        if isinstance(left, Mapping) and str(left.get("来源") or "") == "构筑计量":
            return float(condition.get("右值") or 0)
    return None


def _describe(effect: Mapping) -> tuple:
    atom = effect.get("能力")
    if atom == "追加攻击":
        return (
            "追加",
            int(effect.get("每次主行动最多追加攻击") or 3),
            round(float(effect.get("威力倍率") or 0), 3),
        )
    if atom == "添加状态":
        holder = effect.get("状态") or {}
        attrs = holder.get("百分比属性") or holder.get("属性") or {}
        return ("状态", str(holder.get("名称")), tuple(sorted(dict(attrs).items())))
    if atom == "恢复资源":
        return ("恢复", str(effect.get("资源")), float(effect.get("数值") or 0))
    if atom == "百分比派生":
        return ("派生", str(effect.get("属性")), float(effect.get("百分比") or 0))
    return (str(atom),)


def test_designed_weapons_have_distinct_momentum(data_service) -> None:
    weapons = data_service.entities("武器")
    triggers: dict[str, tuple] = {}
    tiers: dict[str, tuple] = {}
    decay_values: set[int] = set()
    for content_id, weapon in weapons.items():
        if weapon.get("占位"):
            continue
        abilities = (weapon.get("兵势") or {}).get("能力") or ()
        gains: set[tuple[str, str]] = set()
        tier_map: dict[float, tuple] = {}
        for node in abilities:
            if not isinstance(node, Mapping):
                continue
            effects = _flatten(node.get("效果") or ())
            counters = [
                effect for effect in effects if effect.get("能力") == "修改构筑计量"
            ]
            if counters:
                for effect in counters:
                    if str(effect.get("方式") or "增加") == "增加" and float(
                        effect.get("数值") or 0
                    ) > 0:
                        gains.add((str(node.get("事件")), "增加"))
                continue
            threshold = _threshold(node)
            if threshold in (7.0, 8.0, 9.0):
                tier_map[threshold] = tuple(sorted(_describe(effect) for effect in effects))
        assert set(tier_map) == {7.0, 8.0, 9.0}, (
            content_id,
            weapon.get("名称"),
            sorted(tier_map),
        )
        for threshold, described in tier_map.items():
            for item in described:
                if item[0] == "追加":
                    assert item[1] >= 1, (content_id, threshold, item)
                    assert item[2] > 0, (content_id, threshold, item)
        momentum = weapon.get("兵势") or {}
        decay = momentum.get("掉层")
        assert isinstance(decay, int) and 1 <= decay <= 3, (content_id, decay)
        decay_values.add(int(decay))
        for node in abilities:
            if not isinstance(node, Mapping):
                continue
            assert not any(
                effect.get("能力") == "修改构筑计量"
                and effect.get("方式") == "减少"
                for effect in _flatten(node.get("效果") or ())
            ), content_id
        triggers[content_id] = tuple(sorted(gains))
        tiers[content_id] = tuple(sorted(tier_map.items()))

    assert len(decay_values) >= 2, decay_values
    for content_id, signature in triggers.items():
        for other, other_signature in triggers.items():
            if other <= content_id:
                continue
            assert signature != other_signature, (content_id, other, signature)
    for content_id, signature in tiers.items():
        for other, other_signature in tiers.items():
            if other <= content_id:
                continue
            assert signature != other_signature, (content_id, other, signature)


def _status_names(values) -> set[str]:
    names: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, Mapping):
            if node.get("能力") == "添加状态":
                holder = node.get("状态")
                if isinstance(holder, Mapping) and holder.get("名称"):
                    names.add(str(holder["名称"]))
            for child in node.values():
                walk(child)
        elif isinstance(node, (list, tuple)):
            for child in node:
                walk(child)

    for value in values:
        walk(value)
    return names


def test_weapon_passives_are_self_contained(data_service) -> None:
    """武器只能给自己加状态；沿用功法/真意的角色资源就不算专武，算外挂。"""

    cards: set[str] = set()
    for kind in ("功法", "真意"):
        cards |= _status_names(data_service.entities(kind).values())
    weapons = _status_names(data_service.entities("武器").values())
    assert weapons, "武器没有自己的状态"
    assert not (cards & weapons), sorted(cards & weapons)

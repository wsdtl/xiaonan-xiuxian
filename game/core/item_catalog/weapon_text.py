"""武器卡面：把攻魂、六项与兵势九阶渲染成玩家能读的文本。

武器的规则不在功法/真意卡面里，玩家侧此前只能看到名称、器阶和等级。
这里按同一套卡面口径补一份：攻魂、六项、兵势的涨落与各阶效果。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

BASE_ATTRIBUTES = frozenset(
    {"力量", "气血上限", "血气上限", "神魂上限", "精神上限", "防御", "速度"}
)

EVENT_PHRASES = {
    "行动开始": "行动开始时",
    "行动结束": "行动结束时",
    "受到伤害后": "受到伤害后",
    "造成伤害后": "造成伤害后",
    "添加状态后": "被添加状态后",
    "移除状态后": "被移除状态后",
    "闪避后": "闪避后",
    "命中后": "命中后",
    "形态切换后": "形态切换后",
}


def _number(value: object) -> str:
    number = float(value)
    if number == int(number):
        return str(int(number))
    return f"{number:.2f}".rstrip("0").rstrip(".")


def _attribute(name: object, value: object, *, percent: bool = False) -> str:
    number = float(value)
    sign = "+" if number >= 0 else "−"
    suffix = "%" if percent or str(name) not in BASE_ATTRIBUTES else ""
    return f"{name} {sign}{_number(abs(number))}{suffix}"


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


def _phrase(node: Mapping) -> str:
    event = str(node.get("事件") or "")
    for condition in node.get("条件") or ():
        if (
            isinstance(condition, Mapping)
            and condition.get("能力") == "事件事实条件"
            and condition.get("事实") == "状态"
        ):
            name = condition.get("值")
            if event == "添加状态后":
                return f"获得[{name}]后"
            if event == "移除状态后":
                return f"失去[{name}]后"
    return EVENT_PHRASES.get(event, event)


def _cap(node: Mapping) -> str:
    per_action = node.get("每次全场主行动最多触发")
    per_battle = node.get("每场战斗最多触发")
    parts = []
    if per_action:
        parts.append(f"每主行动至多 {_number(per_action)} 次")
    if per_battle:
        parts.append(f"每场至多 {_number(per_battle)} 次")
    return f"（{'，'.join(parts)}）" if parts else ""


def weapon_card(entity: Mapping) -> tuple[str, ...]:
    """武器的玩家可读卡面。"""

    name = str(entity.get("名称") or "")
    lines: list[str] = [name]
    description = str(entity.get("说明") or "").strip()
    if description:
        lines.append(description)
    coefficients = entity.get("攻魂系数")
    if isinstance(coefficients, Mapping) and coefficients:
        lines.append(
            "攻魂："
            + " · ".join(
                f"{key} {_number(value)}" for key, value in coefficients.items()
            )
        )
    stats = entity.get("六项非基础")
    if isinstance(stats, Mapping) and stats:
        lines.append(
            "六项：" + " · ".join(_attribute(key, value) for key, value in stats.items())
        )
    momentum = entity.get("兵势")
    if not isinstance(momentum, Mapping) or not momentum:
        return tuple(lines)
    limit = momentum.get("上限")
    lines.append(f"兵势（最高 {_number(limit or 0)} 阶）")
    gains: list[str] = []
    decays: list[str] = []
    tiers: list[tuple[float, str, str]] = []
    bursts: list[tuple[float, str, str]] = []
    for node in momentum.get("能力") or ():
        if not isinstance(node, Mapping):
            continue
        threshold = _threshold(node)
        comparison, value = threshold if threshold else ("", 0.0)
        effects = _flatten(node.get("效果") or ())
        if any(effect.get("能力") == "修改构筑计量" for effect in effects):
            fact = ""
            for condition in node.get("条件") or ():
                if (
                    isinstance(condition, Mapping)
                    and condition.get("能力") == "战斗事实条件"
                ):
                    fact = str(condition.get("事实") or "")
            for effect in effects:
                if effect.get("能力") != "修改构筑计量":
                    continue
                amount = float(effect.get("数值") or 0)
                if str(effect.get("方式") or "增加") == "减少":
                    prefix = f"未{fact} " if fact else ""
                    decays.append(
                        (
                            f"{_phrase(node)} {prefix}−{_number(amount)}{_cap(node)}",
                            bool(fact),
                        )
                    )
                else:
                    gains.append(f"{_phrase(node)} +{_number(amount)}{_cap(node)}")
            continue
        derived = [effect for effect in effects if effect.get("能力") == "百分比派生"]
        if derived:
            text = "、".join(
                _attribute(effect.get("属性"), effect.get("百分比"), percent=True)
                for effect in derived
            )
            tiers.append((value, comparison, f"{_phrase(node)} {text}"))
            continue
        granted = [
            effect
            for effect in effects
            if effect.get("能力") in ("添加状态", "恢复资源")
        ]
        if granted:
            parts = []
            for effect in granted:
                if effect.get("能力") == "恢复资源":
                    parts.append(
                        f"恢复 {_number(effect.get('数值'))} 点{effect.get('资源')}"
                    )
                    continue
                holder = effect.get("状态") or {}
                attrs = holder.get("百分比属性") or holder.get("属性") or {}
                detail = "、".join(
                    _attribute(key, value, percent=True) for key, value in attrs.items()
                )
                parts.append(f"获得[{holder.get('名称')}]（{detail}）")
            tiers.append((value, comparison, f"{_phrase(node)} " + "；".join(parts)))
            continue
        for effect in effects:
            if effect.get("能力") != "追加攻击":
                continue
            ratio = _number(effect.get("威力倍率") or 0)
            count = _number(effect.get("每次主行动最多追加攻击") or 3)
            bursts.append((value, comparison, f"{_phrase(node)} 追加 {count} 击 ×{ratio}"))
    gains = list(dict.fromkeys(gains))
    decays = list(dict.fromkeys(decays))
    if gains:
        lines.append("涨层：" + "；".join(gains))
    precepts = [text for text, is_precept in decays if is_precept]
    drops = [text for text, is_precept in decays if not is_precept]
    if precepts:
        lines.append("戒律：" + "；".join(precepts))
    if drops:
        lines.append("掉层：" + "；".join(drops))
    # 同效果的连续档位并成区间，避免 1–6 阶写六行。
    entries = [(value, text) for value, _comparison, text in tiers]
    entries.extend((value, text) for value, _comparison, text in bursts)
    entries.sort(key=lambda item: item[0])
    grouped: list[tuple[float, float, str]] = []
    for value, text in entries:
        if grouped and grouped[-1][2] == text and value == grouped[-1][1] + 1:
            grouped[-1] = (grouped[-1][0], value, text)
        else:
            grouped.append((value, value, text))
    for start, end, text in grouped:
        label = (
            f"{_number(start)} 阶"
            if start == end
            else f"{_number(start)}–{_number(end)} 阶"
        )
        lines.append(f"{label}：{text}")
    return tuple(lines)
    limit = momentum.get("上限")
    lines.append(f"兵势（最高 {_number(limit or 0)} 阶）")
    gains: list[str] = []
    decays: list[str] = []
    tiers: list[tuple[float, str, str]] = []
    bursts: list[tuple[float, str, str]] = []
    for node in momentum.get("能力") or ():
        if not isinstance(node, Mapping):
            continue
        threshold = _threshold(node)
        comparison, value = threshold if threshold else ("", 0.0)
        effects = _flatten(node.get("效果") or ())
        if any(effect.get("能力") == "修改构筑计量" for effect in effects):
            fact = ""
            for condition in node.get("条件") or ():
                if (
                    isinstance(condition, Mapping)
                    and condition.get("能力") == "战斗事实条件"
                ):
                    fact = str(condition.get("事实") or "")
            for effect in effects:
                if effect.get("能力") != "修改构筑计量":
                    continue
                amount = float(effect.get("数值") or 0)
                if str(effect.get("方式") or "增加") == "减少":
                    prefix = f"未{fact} " if fact else ""
                    decays.append(
                        (
                            f"{_phrase(node)} {prefix}−{_number(amount)}{_cap(node)}",
                            bool(fact),
                        )
                    )
                else:
                    gains.append(f"{_phrase(node)} +{_number(amount)}{_cap(node)}")
            continue
        derived = [effect for effect in effects if effect.get("能力") == "百分比派生"]
        if derived:
            text = "、".join(
                _attribute(effect.get("属性"), effect.get("百分比"), percent=True)
                for effect in derived
            )
            tiers.append((value, comparison, f"{_phrase(node)} {text}"))
            continue
        granted = [
            effect
            for effect in effects
            if effect.get("能力") in ("添加状态", "恢复资源")
        ]
        if granted:
            parts = []
            for effect in granted:
                if effect.get("能力") == "恢复资源":
                    parts.append(
                        f"恢复 {_number(effect.get('数值'))} 点{effect.get('资源')}"
                    )
                    continue
                holder = effect.get("状态") or {}
                attrs = holder.get("百分比属性") or holder.get("属性") or {}
                detail = "、".join(
                    _attribute(key, value, percent=True) for key, value in attrs.items()
                )
                parts.append(f"获得[{holder.get('名称')}]（{detail}）")
            tiers.append((value, comparison, f"{_phrase(node)} " + "；".join(parts)))
            continue
        for effect in effects:
            if effect.get("能力") != "追加攻击":
                continue
            ratio = _number(effect.get("威力倍率") or 0)
            count = _number(effect.get("每次主行动最多追加攻击") or 3)
            bursts.append((value, comparison, f"{_phrase(node)} 追加 {count} 击 ×{ratio}"))
    gains = list(dict.fromkeys(gains))
    decays = list(dict.fromkeys(decays))
    if gains:
        lines.append("涨层：" + "；".join(gains))
    precepts = [text for text, is_precept in decays if is_precept]
    drops = [text for text, is_precept in decays if not is_precept]
    if precepts:
        lines.append("戒律：" + "；".join(precepts))
    if drops:
        lines.append("掉层：" + "；".join(drops))
    # 同效果的连续档位并成区间，避免 1–6 阶写六行。
    tiers.sort()
    grouped: list[tuple[float, float, str]] = []
    for value, _comparison, text in tiers:
        if grouped and grouped[-1][2] == text and value == grouped[-1][1] + 1:
            grouped[-1] = (grouped[-1][0], value, text)
        else:
            grouped.append((value, value, text))
    for start, end, text in grouped:
        label = f"{_number(start)} 阶" if start == end else f"{_number(start)}–{_number(end)} 阶"
        lines.append(f"{label}：{text}")
    for value, _comparison, text in sorted(bursts):
        lines.append(f"{_number(value)} 阶：{text}")
    return tuple(lines)

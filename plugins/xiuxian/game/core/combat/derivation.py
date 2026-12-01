"""战斗派生属性管线。

只处理“数值属性之间”的固定派生，不处理事件、状态触发或效果窗口。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass


class DerivationError(ValueError):
    """派生规则非法。"""


@dataclass(frozen=True)
class DerivationRule:
    """一条固定派生：source -> target。"""

    name: str
    source: str
    target: str
    ratio: float
    priority: int = 0
    consume_source: bool = False
    source_cap: float | None = None
    round_to: float = 0.0
    replace_target: bool = False


def _reaches(graph: Mapping[str, set[str]], start: str, goal: str) -> bool:
    """判断当前无环图中是否已有 start -> goal 的路径。"""

    stack = [start]
    seen: set[str] = set()
    while stack:
        node = stack.pop()
        if node == goal:
            return True
        if node in seen:
            continue
        seen.add(node)
        stack.extend(graph.get(node, ()))
    return False


class DerivationPipeline:
    """按优先级单向计算派生属性。

    - 按优先级取无环子集；会闭合环的后置规则跳过，避免合法装备组合让战斗崩溃；
    - 每条规则在一次 apply 中只执行一次；
    - consume_source 为真的规则会消费源属性，后续规则不能再消费；
    - source_cap 只取源属性超过上限的部分。
    """

    def __init__(self, rules: tuple[DerivationRule, ...]) -> None:
        if not rules:
            raise DerivationError("派生规则不能为空")
        ordered = tuple(sorted(rules, key=lambda rule: (rule.priority, rule.name)))
        self._rules, self._skipped_rules = self._acyclic_subset(ordered)

    @property
    def skipped_rules(self) -> tuple[DerivationRule, ...]:
        """因会形成环而按优先级跳过的规则（只读）。"""

        return self._skipped_rules

    @staticmethod
    def _acyclic_subset(
        rules: tuple[DerivationRule, ...],
    ) -> tuple[tuple[DerivationRule, ...], tuple[DerivationRule, ...]]:
        graph: dict[str, set[str]] = {}
        accepted: list[DerivationRule] = []
        skipped: list[DerivationRule] = []
        for rule in rules:
            if rule.source == rule.target or _reaches(graph, rule.target, rule.source):
                skipped.append(rule)
                continue
            graph.setdefault(rule.source, set()).add(rule.target)
            accepted.append(rule)
        return tuple(accepted), tuple(skipped)

    def apply(
        self,
        values: Mapping[str, float],
        *,
        effective: Callable[[str], float] | None = None,
    ) -> dict[str, float]:
        result = {str(key): float(value) for key, value in values.items()}
        consumed: set[str] = set()
        read = effective or (lambda key: result.get(key, 0.0))
        for rule in self._rules:
            if rule.consume_source and rule.source in consumed:
                continue
            source = float(read(rule.source))
            if rule.source_cap is not None:
                source = max(0.0, source - float(rule.source_cap))
            if source <= 0:
                continue
            gained = source * float(rule.ratio)
            if rule.round_to:
                gained = round(gained / rule.round_to) * rule.round_to
            if rule.replace_target:
                result[rule.target] = gained
            else:
                result[rule.target] = result.get(rule.target, 0.0) + gained
            if rule.consume_source:
                consumed.add(rule.source)
        return result

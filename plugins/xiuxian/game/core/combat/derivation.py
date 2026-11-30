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


class DerivationPipeline:
    """按优先级单向计算派生属性。

    - 规则图必须无环；
    - 每条规则在一次 apply 中只执行一次；
    - consume_source 为真的规则会消费源属性，后续规则不能再消费；
    - source_cap 只取源属性超过上限的部分。
    """

    def __init__(self, rules: tuple[DerivationRule, ...]) -> None:
        if not rules:
            raise DerivationError("派生规则不能为空")
        self._rules = tuple(sorted(rules, key=lambda rule: (rule.priority, rule.name)))
        self._check_cycles()

    def _check_cycles(self) -> None:
        graph: dict[str, set[str]] = {}
        for rule in self._rules:
            if rule.source == rule.target:
                raise DerivationError(f"派生自环:{rule.name}")
            graph.setdefault(rule.source, set()).add(rule.target)
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(node: str) -> None:
            if node in visited:
                return
            if node in visiting:
                raise DerivationError(f"派生图有环:{node}")
            visiting.add(node)
            for child in graph.get(node, ()):
                visit(child)
            visiting.remove(node)
            visited.add(node)

        for node in tuple(graph):
            visit(node)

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

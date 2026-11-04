"""目标分支判据的共享导入、常量与工具。"""
from __future__ import annotations

import json
import random
from pathlib import Path
from types import SimpleNamespace

import pytest

from game.core.combat.mechanics import AbilityRuntime
from game.core.combat.models import RuleNode

DATA = Path(__file__).resolve().parents[3] / "data"


def _walk(value):
    stack = [value]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            yield node
            stack.extend(item for item in node.values() if isinstance(item, (dict, list)))
        elif isinstance(node, list):
            stack.extend(node)


class _FakeRuntime(AbilityRuntime):
    def __init__(self) -> None:
        pass

    def _conditions_allow(self, context, source, target, conditions, event_amount, event_values, tags):
        return bool(conditions and conditions[0])

    def _select_targets(self, context, source, target, value):
        return [] if value.get("范围") == "empty" else [SimpleNamespace(id="target")]


def _branch(target: dict, *, condition: bool | None = None, weight: int = 1):
    value = {"目标": target, "权重": weight}
    if condition is not None:
        value["条件"] = [condition]
    return value

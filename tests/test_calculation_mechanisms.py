"""计算机制防回归：展示层不得倒推领域计数，Started 必须显式带人物数。"""

from __future__ import annotations

import ast
from dataclasses import fields
from pathlib import Path

import pytest

from game.core.exploration.contracts import ExplorationStarted
from game.core.gathering.contracts import GatheringStarted
from game.core.retreat.contracts import RetreatStarted
from game.core.exploration.service import _companion_count_from_results as _exploration_companions
from game.core.gathering.service import _companion_count_from_results as _gathering_companions
from game.core.retreat.service import _companion_count_from_results as _retreat_companions

REPLY_ROOT = Path("game/cmd")
CORE_ROOT = Path("game/core")

FORBIDDEN = (
    "formal_unit_count - companion_count",
    "formal_character_count - companion_count",
    "gathering_unit_count - companion_count",
    "total_battles - battle_count",
    "total_battles - unlocked_battles",
    "maximum_rounds - completed_rounds",
    "next_level_contribution - total_contribution",
    "delivery_after - quantity",
)


def test_reply_does_not_subtract_domain_counts():
    offenders = []
    for path in REPLY_ROOT.rglob("reply.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub):
                expression = ast.unparse(node)
                for pattern in FORBIDDEN:
                    if pattern in expression:
                        offenders.append(f"{path}:{node.lineno} {expression}")
    assert offenders == []


def test_started_contracts_expose_character_count():
    for contract in (ExplorationStarted, RetreatStarted, GatheringStarted):
        names = {field.name for field in fields(contract)}
        assert "character_count" in names
        assert "companion_count" in names


def test_started_constructors_pass_character_count():
    missing = []
    for path in CORE_ROOT.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = ast.unparse(node.func)
            if not name.endswith("Started"):
                continue
            keys = {keyword.arg for keyword in node.keywords if keyword.arg}
            if "character_count" not in keys:
                missing.append(f"{path}:{node.lineno} {name}")
    assert missing == []


def test_replay_does_not_subtract_units():
    offenders = []
    for path in CORE_ROOT.rglob("service.py"):
        text = path.read_text(encoding="utf-8")
        for line_number, line in enumerate(text.splitlines(), start=1):
            if "companion_count=" in line and "len(participants)" in line and "-" in line:
                offenders.append(f"{path}:{line_number} {line.strip()}")
    assert offenders == []


def test_legacy_companion_counts_come_from_results():
    assert _exploration_companions(
        {
            "用户结果": {
                "u1": {
                    "角色": {
                        "player": {"道侣": False},
                        "companion": {"道侣": True},
                    }
                }
            }
        }
    ) == 1
    assert _gathering_companions(
        {"用户结果": {"u1": {"道侣相助": "陆清和"}, "u2": {"道侣相助": ""}}}
    ) == 1
    assert _retreat_companions(
        {"用户结果": {"u1": {"道侣": {"名称": "陆清和"}}, "u2": {}}}
    ) == 1

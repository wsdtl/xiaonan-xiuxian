"""判据 迁移-021｜调用边界

域：架构
规则来源：当前代码行为与该领域测试
判什么：命令层不分支业务动作，展示层不倒推领域计数。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：调用边界规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import ast
from dataclasses import fields
from pathlib import Path


def _python_files(root: str) -> list[Path]:
    return sorted(Path(root).rglob("*.py"))


def test_command_layer_has_no_business_action_branch() -> None:
    forbidden = ("if action ==", "elif action ==", "if action in", "elif action in")
    for path in _python_files("game/cmd"):
        text = path.read_text(encoding="utf-8")
        for marker in forbidden:
            assert marker not in text, f"{path}: 命令层仍在分支业务动作：{marker}"


def test_command_layer_does_not_read_location_eligibility() -> None:
    forbidden = ("available_functions", "plant_pool", "mineral_pool")
    for path in _python_files("game/cmd"):
        text = path.read_text(encoding="utf-8")
        for marker in forbidden:
            assert marker not in text, f"{path}: 命令层仍在读地点资格：{marker}"


def test_auto_travel_does_not_read_gameplay_tiers() -> None:
    text = Path("game/core/auto_travel/service.py").read_text(encoding="utf-8")
    assert "cultivator_tiers" not in text
    assert "beast_tiers" not in text


def test_panel_has_no_terrain_or_position_button_path() -> None:
    text = Path("game/features/weizhi/service.py").read_text(encoding="utf-8")
    assert "terrain_actions" not in text
    assert '_actions_for("位置")' not in text


FORBIDDEN_REPLY_ARITHMETIC = (
    "formal_unit_count - companion_count",
    "formal_character_count - companion_count",
    "gathering_unit_count - companion_count",
    "total_battles - battle_count",
    "total_battles - unlocked_battles",
    "maximum_rounds - completed_rounds",
    "next_level_contribution - total_contribution",
    "delivery_after - quantity",
)


def test_reply_does_not_subtract_domain_counts() -> None:
    offenders = []
    for path in _python_files("game/cmd"):
        if path.name != "reply.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub):
                expression = ast.unparse(node)
                for pattern in FORBIDDEN_REPLY_ARITHMETIC:
                    if pattern in expression:
                        offenders.append(f"{path}:{node.lineno} {expression}")
    assert offenders == []


def test_started_contracts_expose_character_count() -> None:
    from game.core.exploration.contracts import ExplorationStarted
    from game.core.gathering.contracts import GatheringStarted
    from game.core.retreat.contracts import RetreatStarted

    for contract in (ExplorationStarted, RetreatStarted, GatheringStarted):
        names = {field.name for field in fields(contract)}
        assert "character_count" in names
        assert "companion_count" in names


def test_started_constructors_pass_character_count() -> None:
    missing = []
    for path in _python_files("game/core"):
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


def test_replay_does_not_subtract_units() -> None:
    offenders = []
    for path in _python_files("game/core"):
        if path.name != "service.py":
            continue
        text = path.read_text(encoding="utf-8")
        for line_number, line in enumerate(text.splitlines(), start=1):
            if "companion_count=" in line and "len(participants)" in line and "-" in line:
                offenders.append(f"{path}:{line_number} {line.strip()}")
    assert offenders == []


def test_legacy_companion_counts_come_from_results() -> None:
    from game.core.exploration.service import _companion_count_from_results as explore
    from game.core.gathering.service import _companion_count_from_results as gather
    from game.core.retreat.service import _companion_count_from_results as retreat

    assert explore(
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
    assert gather(
        {"用户结果": {"u1": {"道侣相助": "陆清和"}, "u2": {"道侣相助": ""}}}
    ) == 1
    assert retreat(
        {"用户结果": {"u1": {"道侣": {"名称": "陆清和"}}, "u2": {}}}
    ) == 1

COVERS = (
    "game/core/exploration/",
    "game/core/gathering/",
    "game/core/retreat/",
)
ALWAYS = False

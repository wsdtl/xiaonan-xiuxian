"""判据 迁移-027｜命令面

域：命令
规则来源：当前代码行为与该领域测试
判什么：命令面收口后的根命令与文本回归。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：命令面规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import json
from pathlib import Path

from game.cmd.help_registry import help_registry
from main import create_app


def _load(relative: str):
    return json.loads(Path(relative).read_text(encoding="utf-8"))


def test_root_surface_has_no_old_entrypoints() -> None:
    create_app()
    for command in ("探险", "结束探险", "探险结束", "闭关", "出关", "采药", "结束采药", "采药结束", "采矿", "挖矿", "结束采矿", "结束挖矿", "挖矿结束", "采矿结束", "结束托管", "宗门战", "炼丹", "炼丹目录", "炼器", "炼器目录", "炼阵", "炼阵目录"):
        assert help_registry.find(command) is not None, command
    for command in ("开始探险", "探险进度", "探险结果", "探始", "探终", "开始闭关", "闭关开始", "闭关进度", "闭关结束", "闭关结果", "闭始", "闭终", "采药进度", "采矿进度", "采药结果", "采矿结果", "药始", "药终", "矿始", "矿终", "开始采药", "开始采矿", "接战", "拒战", "锁阵", "开丹炉", "开炉", "阵法审查"):
        assert help_registry.find(command) is None, command


def test_action_and_craft_buttons_use_new_roots() -> None:
    location = _load("data/世界/展示/按钮/地点功能.json")
    alchemy = _load("data/物品/展示/按钮.json")
    forging = _load("data/物品/展示/炼器-按钮.json")
    formation = _load("data/物品/展示/阵法-按钮.json")
    commands = [
        str(row["命令"])
        for rows in (location, alchemy, forging, formation)
        for row in rows
    ]
    forbidden = ("开始探险", "开始闭关", "开始采药", "开始采矿", "开丹炉", "开炉", "阵法审查")
    assert not any(command.startswith(word) for command in commands for word in forbidden)
    assert any(command.startswith("炼丹目录") for command in commands)
    assert any(command.startswith("炼器目录") for command in commands)
    assert any(command.startswith("炼阵目录") for command in commands)


def test_retreat_buttons_and_hosting_use_only_two_commands() -> None:
    buttons = _load("data/玩法/行动/闭关/展示/按钮.json")
    commands = {str(row["命令"]) for row in buttons}
    assert commands <= {"闭关", "出关", "帮助 闭关"}
    assert "闭关" in commands
    assert "出关" in commands

    hosting = _load("data/玩法/行动/托管/规则/托管.json")
    retreat = hosting["活动"]["闭关"]
    assert retreat["开始命令"] == "闭关"
    assert retreat["结束命令"] == "出关"
    exploration = hosting["活动"]["探险"]
    assert exploration["开始命令"] == "探险"
    assert exploration["结束命令"] == "结束探险"
    herb = hosting["活动"]["采药"]
    assert herb["开始命令"] == "采药"
    assert herb["结束命令"] == "结束采药"
    ore = hosting["活动"]["采矿"]
    assert ore["开始命令"] == "采矿"
    assert ore["结束命令"] == "结束采矿"


def test_exploration_buttons_use_registered_commands() -> None:
    buttons = _load("data/玩法/行动/探险/展示/按钮.json")
    commands = {str(row["命令"]) for row in buttons}
    assert commands <= {"探险", "结束探险", "帮助 探险"}
    assert "探险" in commands
    assert "结束探险" in commands


def test_gathering_buttons_use_two_root_commands() -> None:
    for name, end in (("采药", "结束采药"), ("采矿", "结束采矿")):
        buttons = _load(f"data/玩法/行动/{name}/展示/按钮.json")
        commands = {str(row["命令"]) for row in buttons}
        assert name in commands
        assert end in commands
        assert not any("进度" in command or "结果" in command for command in commands)
        assert not any("上一页" in command or "下一页" in command for command in commands)

COVERS = (
    "data/世界/展示/按钮/地点功能.json",
    "data/物品/展示/按钮.json",
    "data/物品/展示/炼器-按钮.json",
    "data/物品/展示/阵法-按钮.json",
    "data/玩法/行动/{name}/展示/按钮.json",
    "data/玩法/行动/托管/规则/托管.json",
    "data/玩法/行动/探险/展示/按钮.json",
    "data/玩法/行动/闭关/展示/按钮.json",
    "game/cmd/",
)
ALWAYS = False

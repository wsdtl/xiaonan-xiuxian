"""判据 存档-003｜语义

域：存档
规则来源：当前核心服务对 player_state 的逐域读取
判什么：每个人物、每个已存领域都能被当前服务读出来，不靠兼容层。
不判什么：不判业务数值、奖励与页面展示。
覆盖：见 COVERS。
反例：旧字段/孤儿关系/失效引用导致当前服务读取异常。
"""
from dataclasses import replace

import game.app as app
import game.config as game_config_module

from tests.支持.审查.存档语义 import audit_saves

COVERS = (
    "database/",
    "game/",
)
ALWAYS = False


def test_save_semantics(save_copy, monkeypatch) -> None:
    original = game_config_module.game_config
    isolated = replace(
        original,
        database=replace(original.database, path=save_copy),
    )
    monkeypatch.setattr(game_config_module, "game_config", isolated)
    monkeypatch.setattr(app, "game_config", isolated)

    count, errors = audit_saves(save_copy)
    assert count > 0
    assert not errors, errors

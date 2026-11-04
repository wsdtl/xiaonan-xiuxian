"""判据 存档-002｜结构

域：存档
规则来源：player_state 列结构与逻辑条目结构
判什么：player_state 列是 user_id/state_json/version/updated_at；每个逻辑条目键完整；当前领域都能读出来。
不判什么：不判业务数值、历史结算内容与存档数量。
覆盖：见 COVERS。
反例：player_state 缺列，或条目缺 version/updated_at。
"""
from tests.支持.审查.存档结构 import inspect

COVERS = ("database/",)
ALWAYS = False


def test_save_structure(save_copy) -> None:
    report, problems = inspect(save_copy)
    assert not problems, problems
    assert report
    bad = [row for row in report if row[2]]
    assert not bad, bad

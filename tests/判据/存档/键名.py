"""判据 存档-001｜键名

域：存档
规则来源：player_state 的当前条目键名
判什么：每个存档条目的键恰好是 value/version/updated_at；不得混用新旧键名。
不判什么：不判业务字段语义、条目内容与存档数量。
覆盖：见 COVERS。
反例：条目里出现旧键名或新旧混写。
"""
from tests.支持.审查.存档键名 import inspect

COVERS = ("database/",)
ALWAYS = False


def test_save_keys(save_copy) -> None:
    report, mixed = inspect(save_copy)
    assert report
    assert not mixed
    bad = [row for row in report if row[2]]
    assert not bad, bad

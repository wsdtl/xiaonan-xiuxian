"""判据 数据-117｜兑换码

域：数据
规则来源：码表是内容；启动期必须拒绝格式错误、重复码与非法限次
判什么：正式码表唯一且格式正确；重复码在初始化阶段直接失败。
不判什么：不判兑换发放数值平衡与玩家实际领取。
覆盖：data/玩法/查看与工具/兑换码/、game/features/duihuan/。
反例：两个编号写同一个码，启动不报错，后一个码永久不可达。
"""
from types import SimpleNamespace

import pytest

from game.core.data import JsonDataError
from game.features.duihuan.service import CODE_PATTERN, DuihuanFeature

COVERS = ("data/玩法/查看与工具/兑换码/", "game/features/duihuan/")
ALWAYS = False


def test_exchange_codes_are_unique_and_valid(data_service) -> None:
    seen: dict[str, str] = {}
    for code_id, row in sorted(data_service.entities("兑换码").items()):
        raw = str(row.get("码") or "")
        code = " ".join(raw.split()).upper()
        assert CODE_PATTERN.fullmatch(code), f"{code_id}: {raw!r}"
        assert code not in seen, f"{code_id} 与 {seen.get(code)} 重复：{code}"
        seen[code] = code_id
        limit = row.get("每人限次", 1)
        assert isinstance(limit, int) and not isinstance(limit, bool) and limit >= 1


def test_duplicate_code_fails_startup_index() -> None:
    feature = object.__new__(DuihuanFeature)
    feature._codes = {}
    feature._data = SimpleNamespace(
        entities=lambda _section: {
            "640001": {"编号": "640001", "码": "2026", "每人限次": 1},
            "640002": {"编号": "640002", "码": "2026", "每人限次": 1},
        }
    )
    with pytest.raises(JsonDataError, match="兑换码重复"):
        feature._index_codes()

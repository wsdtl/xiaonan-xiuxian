"""判据 架构-204｜当前契约

域：架构 / 持久事实 / 战报
规则来源：业务只读取当前唯一格式，数据库结构演进继续保留。
判什么：旧压缩载荷、未知库存、历史阵法短品级和缺失战报事实被拒绝；后置事件不补造行动。
不判什么：不访问玩家存档，不将正常业务默认值和平台身份映射视为旧兼容。
覆盖：见 COVERS。
反例：未知物品被静默隐藏，缺初始快照被终局值冒充，后置事件伪造施放。
"""
import asyncio

import pytest

from game.core.asset import AssetStateError
from game.core.combat import CombatantSpec, CombatRequest, CombatReportSpec
from game.core.combat.animation import _event_metadata
from game.core.data import JsonDataError
from game.core.database import StateMutation, TransactionCommand
from game.core.database.storage import _pack_json, _unpack_json
from game.core.formation.service import _grade_name, _grade_order

COVERS = ("game/core/database/storage.py", "game/core/asset/", "game/core/combat/animation.py",
          "game/core/formation/", "static/character/")
ALWAYS = False


def test_storage_requires_current_payload_format():
    value = '{"事实": 1}'
    assert _unpack_json(_pack_json(value)) == value
    with pytest.raises(ValueError, match="当前压缩格式"):
        _unpack_json(value)


def test_unknown_inventory_is_not_hidden(services):
    async def run():
        database = services.core.database
        await database.commit(TransactionCommand("invalid-stock", "seed", "判据准备", (
            StateMutation("invalid-stock", "inventory", "01999999", {"编号": "999999", "品级": "01", "数量": 1}, 0),
        ), {}))
        with pytest.raises(AssetStateError):
            await services.core.asset.snapshot("invalid-stock")
    asyncio.run(run())


@pytest.mark.parametrize("grade", ("黄", "玄", "地", "天", "圣"))
def test_formation_requires_full_grade_name(grade):
    with pytest.raises(ValueError):
        _grade_name(grade)
    with pytest.raises(JsonDataError):
        _grade_order(grade)


def test_status_event_requires_snapshot():
    with pytest.raises(ValueError, match="完整状态快照"):
        _event_metadata({"type": "status_remove"}, {"kind": "移除状态后", "details": []})


def test_report_never_reconstructs_action_or_initial_resources(services):
    core = services.core
    attrs = {"力量": 10, "攻击": 10, "气血上限": 1000, "血气上限": 1000,
             "神魂上限": 1000, "精神上限": 1000, "速度": 100, "命中率": 100}
    def unit(number):
        return CombatantSpec(id=number, name=number, attributes=attrs, health=1000,
                             soul=1000, spirit=1000, attack_ratio=1)
    result = asyncio.run(core.combat.execute(CombatRequest((unit("a"),), (unit("b"),),
        seed=17, action_limit=1, report=CombatReportSpec())))
    report = dict(result.report)
    assert any(row["kind"] == "普通攻击前" for row in report["events"])
    report["events"] = tuple(row for row in report["events"] if row["kind"] != "普通攻击前")
    _, views = core.combat.build_report_view(report)
    assert not any(row["type"] == "action" for row in views["animation"]["events"])
    participants = [dict(row) for row in report["participants"]]
    participants[0].pop("initial_resources")
    report["participants"] = participants
    with pytest.raises(KeyError, match="initial_resources"):
        core.combat.build_report_view(report)

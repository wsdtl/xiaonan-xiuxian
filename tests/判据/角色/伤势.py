"""判据 角色-151｜长期伤势

域：角色 / 战斗
规则来源：自生六类纯派生、外来二十件纯派生，全部不进响应窗口
判什么：120 自生 + 20 外来；每境 6 条；无监听/响应ID。
不判什么：不判具体治疗流程与叠层上限。
覆盖：data/角色/内容/伤势/、game/core/injury/。
反例：伤势又带回监听或响应窗口。
"""
import json
from pathlib import Path

from game.core.combat.models import RuntimeCombatantSnapshot

COVERS = ("data/角色/内容/伤势/", "game/core/injury/")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_long_term_injuries_are_pure_derived(services) -> None:
    status = services.core.injury.status()
    assert status.injury_count == 140
    assert status.self_generated_count == 120
    assert status.external_count == 20

    root = ROOT / "data/角色/内容/伤势"
    self_files = list((root / "境界自生").rglob("*.json"))
    external_files = list((root / "外来伤势").glob("*.json"))
    assert len(self_files) == 120
    assert len(external_files) == 20

    realms = {}
    for path in self_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        realms.setdefault(data["境界"], []).append(path)
        text = json.dumps(data, ensure_ascii=False)
        assert "监听" not in text, path
        assert "响应ID" not in text, path
        assert "响应方式" not in text, path
    assert len(realms) == 20
    assert all(len(rows) == 6 for rows in realms.values())

    for path in external_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        text = json.dumps(data, ensure_ascii=False)
        assert "监听" not in text, path
        assert "响应ID" not in text, path
        assert "响应方式" not in text, path
        assert data["匹配状态"], path


def test_injury_layer_is_not_status(services) -> None:
    snapshot = RuntimeCombatantSnapshot(
        id="injury-layer",
        name="伤势测试",
        attributes={"气血上限": 100, "神魂上限": 100, "精神上限": 100},
        health=100,
        spirit=100,
        soul=100,
        injuries=(
            {
                "名称": "裂创",
                "类别": "负面",
                "剩余行动": 3,
                "持续单位": "状态承受者行动",
                "属性": {"受疗加成": -12},
                "层数": 2,
                "层数上限": 3,
            },
            {
                "名称": "缄脉",
                "类别": "负面",
                "剩余行动": 3,
                "持续单位": "状态承受者行动",
                "属性": {},
                "行动限制": ["技能"],
            },
        ),
    )
    engine = services.core.combat._require_engine()
    fighter = engine._build_fighter(snapshot)
    assert not fighter.statuses
    assert len(fighter.injuries) == 2
    assert fighter.value("受疗加成") == 100 - 24
    assert engine._action_restricted(None, fighter, "技能")

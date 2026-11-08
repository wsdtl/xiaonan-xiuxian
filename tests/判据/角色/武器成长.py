"""判据 角色-114｜武器成长独立

域：角色
规则来源：武器等级上限与经验曲线独立于修士闭关等级，不共享成长表。
判什么：武器等级上限为 50，修士等级上限仍为 100；两份规则分开。
不判什么：不判具体经验曲线数值与每次升级耗时。
覆盖：data/角色/规则/装备/武器.json、data/角色/规则/成长/修士修炼.json。
反例：武器等级继续复用修士 100 级上限。
"""

import json
from pathlib import Path

COVERS = (
    "data/角色/规则/装备/武器.json",
    "data/角色/规则/成长/修士修炼.json",
)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_weapon_growth_is_independent() -> None:
    weapon = json.loads(
        (ROOT / "data/角色/规则/装备/武器.json").read_text(encoding="utf-8")
    )
    cultivation = json.loads(
        (ROOT / "data/角色/规则/成长/修士修炼.json").read_text(encoding="utf-8")
    )
    assert weapon["等级上限"] == 50
    assert cultivation["等级上限"] == 100
    assert weapon["等级上限"] != cultivation["等级上限"]

"""判据 角色-101｜六项基础

域：角色
规则来源：力量/气血上限/神魂上限/精神上限/防御/速度
判什么：人物规则恰好六项基础，只保留功法/真意六槽，不再有属性覆盖与气机。
不判什么：不判具体成长数值。
覆盖：见 COVERS。
反例：攻击重新出现，或气机槽/属性覆盖回流。
"""
import json
from pathlib import Path

COVERS = ("data/角色/规则/主体/人物.json", "game/core/growth/")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_six_base_attributes() -> None:
    value = json.loads((ROOT / "data/角色/规则/主体/人物.json").read_text(encoding="utf-8"))
    assert tuple(value["基础属性"]) == (
        "力量", "气血上限", "神魂上限", "精神上限", "防御", "速度"
    )
    assert value["修行槽位"] == {"功法": 6, "真意": 6}
    assert "属性覆盖" not in value
    assert "初始本命武器" not in value["创建"]
    assert value["创建"]["初始武器"] == "710001"

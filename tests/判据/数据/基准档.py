"""判据 数据-114｜战斗基准档

域：数据
规则来源：P0/P1/P2 三档先固定输入，再比较角色强度。
判什么：三档的人物等级、武器等级、血脉、战丹、伤势都落在真实数据范围内。
不判什么：不判实际战斗胜负与数值平衡结果。
覆盖：data/战斗/内容/血脉/、data/物品/内容/丹药/、data/角色/内容/伤势/。
反例：基准档引用不存在的血脉、战丹或超出武器等级上限。
"""

import json
from pathlib import Path

COVERS = (
    "data/战斗/内容/血脉/",
    "data/物品/内容/丹药/",
    "data/角色/内容/伤势/",
)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]

PROFILES = {
    "P0": {"level": 1, "weapon_level": 1, "bloodline": "", "pill": "", "injury": ""},
    "P1": {"level": 30, "weapon_level": 5, "bloodline": "800010", "pill": "120007", "injury": ""},
    "P2": {"level": 70, "weapon_level": 9, "bloodline": "800025", "pill": "120033", "injury": "620001"},
}


def _entity(root: Path, content_id: str) -> dict:
    path = next(root.rglob(content_id + "-*.json"))
    return json.loads(path.read_text(encoding="utf-8"))


def test_benchmark_profiles_are_real() -> None:
    for name, profile in PROFILES.items():
        assert 1 <= profile["level"] <= 100, name
        assert 1 <= profile["weapon_level"] <= 9, name
        if profile["bloodline"]:
            blood = _entity(ROOT / "data/战斗/内容/血脉", profile["bloodline"])
            assert blood["编号"] == profile["bloodline"], name
        if profile["pill"]:
            pill = _entity(ROOT / "data/物品/内容/丹药/战丹", profile["pill"])
            assert pill["编号"] == profile["pill"], name
        if profile["injury"]:
            injury = _entity(ROOT / "data/角色/内容/伤势", profile["injury"])
            assert injury["编号"] == profile["injury"], name

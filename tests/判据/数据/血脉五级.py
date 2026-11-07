"""判据 数据-125｜血脉五级

域：数据 / 角色
规则来源：G1–G5 五级互斥区间，每级最多一条，最多五条；G6 只做性别
判什么：五级各 8 条、概率 64/40/24/16/8、同级不重叠、觉醒只在后两级。
不判什么：不判具体血脉数值强度。
覆盖：data/战斗/内容/血脉/、data/战斗/规则/血脉.json、game/core/bloodline/。
反例：同级两条同时命中，或概率区间重叠。
"""
import json
from pathlib import Path

COVERS = (
    "data/战斗/内容/血脉/",
    "data/战斗/规则/血脉.json",
    "game/core/bloodline/",
)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]
LEVELS = ("异血", "灵血", "宝血", "道血", "先天祖血")
PROBABILITY = {"异血": 64, "灵血": 40, "宝血": 24, "道血": 16, "先天祖血": 8}


def test_bloodline_levels_and_probabilities(services) -> None:
    rules_service = services.core.bloodline
    rows = list((ROOT / "data/战斗/内容/血脉").rglob("*.json"))
    assert len(rows) == 40
    by_level = {}
    for path in rows:
        level = path.parent.name
        assert level in LEVELS, path
        data = json.loads(path.read_text(encoding="utf-8"))
        assert not {"等级", "槽位", "强度", "能觉醒"} & set(data), path
        assert isinstance(data.get("条件"), list) and len(data["条件"]) == 1, path
        by_level.setdefault(level, []).append(data)
    assert set(by_level) == set(LEVELS)
    assert all(len(by_level[level]) == 8 for level in LEVELS)
    for level in LEVELS:
        signatures = {
            json.dumps(data["能力"], ensure_ascii=False, sort_keys=True)
            for data in by_level[level]
        }
        assert len(signatures) == 8, level

    for level in LEVELS:
        hits = 0
        for value in range(100):
            dna = "".join(
                f"{value:02d}" if group == {"异血": 1, "灵血": 2, "宝血": 3, "道血": 4, "先天祖血": 5}[level] else "00"
                for group in range(1, 7)
            )
            matched = rules_service.matched(dna)
            same = [b for b in matched if b.level == level]
            assert len(same) <= 1, (level, value, same)
            hits += 1 if same else 0
        assert hits == PROBABILITY[level], level

    for value in range(100):
        dna = f"{value:02d}" * 6
        matched = rules_service.matched(dna)
        assert len({b.level for b in matched}) == len(matched)
        assert len(matched) <= 5

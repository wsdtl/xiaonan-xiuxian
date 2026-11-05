"""判据 闭关-101｜感悟双源

域：闭关
规则来源：闭关是功法与真意卡片的唯一来源
判什么：闭关规则同时有功法/真意感悟，且各 10%；全池抽取类别正确。
不判什么：不判具体掉落概率随机结果。
覆盖：见 COVERS。
反例：只感悟功法，或真意从别的入口产出。
"""
import json
import random
from pathlib import Path

COVERS = (
    "game/core/retreat/",
    "data/玩法/行动/闭关/",
    "data/玩法/修行/人物培养/规则/",
)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_retreat_generates_both_cards(services) -> None:
    rules = json.loads(
        (ROOT / "data/玩法/行动/闭关/规则/闭关.json").read_text(encoding="utf-8")
    )
    assert rules["功法感悟"]["概率"] == 0.1
    assert rules["真意感悟"]["概率"] == 0.1
    status = services.core.retreat.status()
    assert status.insight_probability == 0.1
    assert status.soul_insight_probability == 0.1
    technique = services.core.retreat._precompute_insights(
        random.Random(1), 1, "功法", 1.0
    )
    intent = services.core.retreat._precompute_insights(
        random.Random(1), 1, "真意", 1.0
    )
    assert technique and all(row["编号"].startswith("40") for row in technique)
    assert intent and all(row["编号"].startswith("41") for row in intent)

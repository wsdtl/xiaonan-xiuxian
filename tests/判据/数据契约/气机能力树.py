"""判据 数据契约-011C｜气机能力树

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：气机卡自带完整属性树，不按编号回查中间层，也不留词条表。
边界：恰好一条固定属性；六项基础属性全部禁止。
不判什么：不判未列出的相邻规则、内容强度与文案风格；但本方向必须通过启动期构筑契约。
覆盖：见 COVERS。
反例：气机能力树出现中间层引用或词条表。
"""
import json
from pathlib import Path

from game.core.combat.builds import validate_builds
from game.core.data import JsonDataService

from tests.支持.审查.构筑边界 import check_section

COVERS = (
    "data/战斗/内容/气机/",
    "game/core/combat/",
    "data/战斗/规则/构筑契约.json",
    "data/战斗/规则/三件套边界.md",
    "data/战斗/定义/原子能力.json",
    "data/基础/定义/属性.json",
)
ALWAYS = False

DATA_ROOT = Path(__file__).resolve().parents[3] / "data"


def test_qiji_cards_carry_their_own_tree(data_service: JsonDataService) -> None:
    counts = validate_builds(data_service)
    assert counts["气机"] > 0
    failures = check_section(data_service, "气机")
    assert not failures, failures
    files = sorted((DATA_ROOT / "战斗/内容/气机").rglob("*.json"))
    assert files, "战斗/内容/气机"
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "引用战斗机制" not in text, path
        assert "引用被动机制" not in text, path
        assert '"词条"' not in text, path


def test_qiji_has_exactly_one_non_base_fixed_attribute() -> None:
    """气机恰好一条固定属性，且不得包含六项基础属性。"""

    base = {"血气上限", "神魂上限", "精神上限", "攻击", "防御", "速度"}
    for path in sorted((DATA_ROOT / "战斗/内容/气机").rglob("*.json")):
        card = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(card, dict) or "能力" not in card:
            continue
        fixed = [ability for ability in card["能力"] if ability.get("能力") == "固定属性加成"]
        assert len(fixed) == 1, f"{path} 气机必须恰好一条固定属性"
        attributes = fixed[0].get("属性")
        assert isinstance(attributes, dict) and attributes, f"{path} 气机固定属性为空"
        assert not set(attributes) & base, (
            f"{path} 气机不得包含基础属性：{sorted(set(attributes) & base)}"
        )


def test_qiji_contract_forbids_six_base_attributes() -> None:
    contract = json.loads(
        (DATA_ROOT / "战斗/规则/构筑契约.json").read_text(encoding="utf-8")
    )
    assert contract["气机"]["固定属性"]["禁止"] == [
        "血气上限", "神魂上限", "精神上限", "攻击", "防御", "速度"
    ]

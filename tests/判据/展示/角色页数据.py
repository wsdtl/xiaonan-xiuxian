"""判据 展示-006｜角色页数据分支

域：展示
规则来源：角色综合展示页的五条数据支线与字段差异
判什么：玩家/道侣/实例/敌人/灵兽数据形状、18 张卡、规则正文、五行与成长字段。
不判什么：不判页面视觉、浏览器渲染与后端 DTO 的真实接入。
覆盖：见 COVERS。
反例：页面数据丢支线、规则正文缺失、灵兽被硬塞构筑或种族。
"""
import json
import pathlib

from game.core.combat.card_text import render_body

COVERS = (
    "static/character/",
    "game/core/combat/card_text.py",
)
ALWAYS = False

ROOT = pathlib.Path(__file__).resolve().parents[3]
DATA_FILE = ROOT / "static/character/data.js"


def _payload() -> dict:
    text = DATA_FILE.read_text(encoding="utf-8").strip()
    prefix = "window.CHARACTER_DATA = "
    assert text.startswith(prefix) and text.endswith(";"), (
        "data.js 必须是 window.CHARACTER_DATA = {...}; 的单赋值"
    )
    return json.loads(text[len(prefix):-1])


def test_character_page_has_four_variants() -> None:
    variants = _payload()["variants"]
    assert [variant["kind"] for variant in variants] == ["道侣", "道侣实例", "敌人", "灵兽"]
    assert [variant["name"] for variant in variants] == ["丽雅", "丽雅", "敌·丽雅", "断云风隼"]


def test_page_has_no_authored_descriptions() -> None:
    payload = _payload()
    for variant in payload["variants"]:
        assert "description" not in variant, f"{variant['name']} 仍有说明"
    for cards in payload["sections"].values():
        for card in cards:
            assert "description" not in card, f"{card['name']} 仍有说明"
    html = (ROOT / "static/character/index.html").read_text(encoding="utf-8")
    assert 'id="description"' not in html


def test_page_has_final_identity_and_equipment_fields() -> None:
    expected = ["血气上限", "神魂上限", "精神上限", "攻击", "防御", "速度"]
    for variant in _payload()["variants"]:
        assert [stat["label"] for stat in variant["finalStats"]] == expected
        identity = variant["identity"]
        for key in ("身份", "种族", "性别", "等级", "境界", "寿元", "经验", "灵石", "宗门贡献", "DNA"):
            assert key in identity and identity[key] != "", f"{variant['name']} 缺 {key}"
        assert variant["spiritTreasure"]
        weapon = variant["weaponInfo"]
        assert set(weapon) == {"名称", "器阶", "等级", "攻击", "经验", "器律"}


def test_character_page_primary_stats_include_soul_next_to_health() -> None:
    variants = _payload()["variants"]
    for variant in variants:
        labels = [stat["label"] for stat in variant["stats"]]
        assert labels[:3] == ["血气上限", "神魂上限", "精神上限"], (
            f"{variant['name']} 主数值顺序错误：{labels[:3]}"
        )
        assert len(labels) == len(set(labels)), f"{variant['name']} 属性重复：{labels}"


def test_page_card_text_matches_render_body() -> None:
    payload = _payload()
    root = ROOT / "data/战斗/内容"
    for section, cards in payload["sections"].items():
        for card in cards:
            matches = list((root / section).rglob(f"{card['number']}-*.json"))
            assert len(matches) == 1, f"{section} {card['number']} 找不到唯一源卡"
            source = json.loads(matches[0].read_text(encoding="utf-8"))
            lines, _ = render_body(source)
            cleaned = [str(line).strip() for line in lines if str(line).strip()]
            assert card["ruleLines"] == cleaned, f"{card['name']} 页面正文与渲染器不一致"


def test_fixed_attribute_text_uses_one_phrase() -> None:
    payload = _payload()
    for section, cards in payload["sections"].items():
        for card in cards:
            text = "\n".join(card["ruleLines"])
            assert "契合：" not in text, f"{card['name']} 仍用“契合”"
            if card.get("attrs"):
                assert "永久获得：" in text, f"{card['name']} 固定属性没有统一文案"


def test_character_page_has_eighteen_cards_with_rules() -> None:
    sections = _payload()["sections"]
    assert {key: len(value) for key, value in sections.items()} == {
        "功法": 6,
        "真意": 6,
        "气机": 6,
    }
    for cards in sections.values():
        for card in cards:
            assert set(card) >= {"number", "name", "type", "ruleLines", "ruleUnknown", "compactRule", "oneLineRule"}
            assert card["ruleLines"], "每张卡必须有可读规则正文"
            assert card["compactRule"], "每张卡必须有对敌速查摘要"
            assert card["oneLineRule"], "每张卡必须有单行完整效果串"
            assert not card["ruleUnknown"], f"未支持的原子能力：{card['ruleUnknown']}"
    for card in sections["气机"]:
        assert card.get("attrs"), "气机必须写固定属性"


def test_five_elements_only_on_instance() -> None:
    variants = _payload()["variants"]
    static, instance, enemy, beast = variants
    assert "fiveElements" not in static
    assert static["fiveNote"] == "实例化后生成"
    assert "fiveElements" not in enemy
    assert enemy["fiveNote"] == "战斗时按规则生成"
    assert "fiveElements" not in beast
    assert beast["fiveNote"] == "战斗时按规则生成"
    five = instance["fiveElements"]
    assert set(five) == {"木", "火", "土", "金", "水"}
    assert abs(sum(five.values()) - 100) < 1e-6


def test_base_attributes_have_six_entries_with_speed_mechanism() -> None:
    variants = _payload()["variants"]
    for variant in variants:
        growth = variant["growth"]
        labels = [item["label"] for item in growth]
        assert len(growth) == 6, f"{variant['name']} 基础属性不是六项：{labels}"
        assert len(labels) == len(set(labels)), f"{variant['name']} 基础属性重复：{labels}"
        speed = next(item for item in growth if item["label"] == "速度")
        if variant["kind"] == "灵兽":
            assert isinstance(speed.get("value"), (int, float)), "灵兽速度必须有每级值"
        else:
            assert speed.get("value") is None and speed.get("note"), "修士速度必须标注另计机制"


def test_enemy_and_beast_fields_are_explicit() -> None:
    variants = _payload()["variants"]
    enemy = variants[2]
    beast = variants[3]
    assert enemy["levelRange"] == [1, 60]
    assert enemy["gender"] in {"男", "女"}
    assert enemy["roleRule"] == "敌方修士"
    assert enemy["meta"]["hasGrowth"] is True
    assert enemy["growth"], "敌方修士走全局修士成长，不能显示为空"
    assert enemy["meta"]["hasDrops"] is True
    assert enemy["meta"]["hasEncounter"] is True
    assert beast["build"] is None
    assert beast["weapon"] is None
    assert beast["race"] is None
    assert beast["gender"] in {"男", "女"}
    assert beast["roleRule"] == "灵兽"
    assert beast["growth"], "灵兽必须有每级成长"
    assert beast["meta"]["hasGrowth"] is True


def test_character_page_avatar_assets_exist() -> None:
    variants = _payload()["variants"]
    for variant in variants:
        if variant.get("avatarMode") == "generated" and not variant.get("avatar"):
            continue
        avatar = (DATA_FILE.parent / variant["avatar"]).resolve()
        assert avatar.is_file(), f"头像不存在：{avatar}"

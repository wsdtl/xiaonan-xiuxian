"""判据 展示-006｜角色页数据分支

域：展示
规则来源：角色综合展示页的三条数据支线
判什么：静态道侣、道侣实例、敌人各自的数据形状，五行只在实例出现，18 张卡完整。
不判什么：不判页面视觉、浏览器渲染与后端 DTO 的真实接入。
覆盖：见 COVERS。
反例：页面数据丢支线、五行缺失或气机描述退回 Python 字典。
"""
import json
import pathlib
import re

COVERS = ("static/character/",)
ALWAYS = False

ROOT = pathlib.Path(__file__).resolve().parents[3]
DATA_FILE = ROOT / "static/character/data.js"


def _payload() -> dict:
    text = DATA_FILE.read_text(encoding="utf-8")
    match = re.fullmatch(r"window\.CHARACTER_DATA = (.*);\s*", text, re.S)
    assert match, "data.js 必须是 window.CHARACTER_DATA = {...}; 的单赋值"
    return json.loads(match.group(1))


def test_character_page_has_four_variants() -> None:
    variants = _payload()["variants"]
    assert [variant["kind"] for variant in variants] == ["玩家", "道侣", "道侣实例", "敌人"]
    assert [variant["name"] for variant in variants] == ["云中鹤", "丽雅", "丽雅", "敌·丽雅"]
    player = variants[0]
    assert player["preview"] is True
    assert player["avatarMode"] == "generated"
    assert player["fiveElements"] == {"木": 30, "火": 20, "土": 20, "金": 20, "水": 10}


def test_character_page_has_eighteen_cards() -> None:
    sections = _payload()["sections"]
    assert {key: len(value) for key, value in sections.items()} == {
        "功法": 6,
        "真意": 6,
        "气机": 6,
    }
    for cards in sections.values():
        for card in cards:
            assert set(card) >= {"number", "name", "description", "type"}
            assert not str(card["description"]).startswith("{"), "描述不能是 Python 字典文本"
    for card in sections["气机"]:
        assert card.get("attrs"), "气机必须写固定属性"


def test_five_elements_only_on_instance() -> None:
    variants = _payload()["variants"]
    player, static, instance, enemy = variants
    assert player["fiveElements"]
    assert "fiveElements" not in static
    assert static["fiveNote"] == "实例化后生成"
    assert "fiveElements" not in enemy
    assert enemy["fiveNote"] == "战斗时按规则生成"
    five = instance["fiveElements"]
    assert set(five) == {"木", "火", "土", "金", "水"}
    assert abs(sum(five.values()) - 100) < 1e-6
    assert "fiveNote" not in instance
    assert "fiveElements" in player


def test_character_page_avatar_assets_exist() -> None:
    variants = _payload()["variants"]
    for variant in variants:
        if variant.get("avatarMode") == "generated" and not variant.get("avatar"):
            continue
        avatar = (DATA_FILE.parent / variant["avatar"]).resolve()
        assert avatar.is_file(), f"头像不存在：{avatar}"

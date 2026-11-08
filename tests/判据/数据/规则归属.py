"""判据 数据-134｜规则归属

域：数据
规则来源：规则按“基础 → 领域 → 玩法组件”三层归位
判什么：所有规则 JSON 都在允许的层；领域公共规则不再藏在玩法组件里。
不判什么：不判规则取值。
覆盖：见 COVERS。
反例：五行回到战报组件，器阶回到炼器组件。
"""
from pathlib import Path

COVERS = ("data/基础/规则/", "data/角色/规则/", "data/物品/规则/", "data/战斗/规则/", "data/世界/规则/", "data/玩法/")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]

DOMAIN_RULES = {
    "角色/规则/主体/人物.json",
    "角色/规则/主体/道侣.json",
    "角色/规则/状态/初始状态.json",
    "战斗/规则/五行.json",
    "战斗/规则/时序.json",
    "世界/规则/地势.json",
    "世界/规则/地形分区.json",
    "世界/规则/行程.json",
    "物品/规则/器阶.json",
    "物品/规则/使用.json",
    "物品/规则/基础物品/升阶.json",
}
COMPONENT_RULES = {
    "玩法/炼制/炼丹/规则/丹则.json",
    "玩法/炼制/炼器/规则/器则.json",
    "玩法/炼制/炼阵/规则/炼制.json",
    "玩法/宗门/宗门事务/规则/宗门.json",
}


def test_rules_live_in_the_right_layer() -> None:
    allowed = (
        "基础/规则/", "角色/规则/", "物品/规则/", "战斗/规则/", "世界/规则/", "玩法/"
    )
    for path in (ROOT / "data").rglob("*.json"):
        relative = path.relative_to(ROOT / "data").as_posix()
        if "/规则/" not in f"/{relative}" or "/展示/规则/" in f"/{relative}":
            continue
        assert relative.startswith(allowed), relative
    for relative in DOMAIN_RULES | COMPONENT_RULES:
        assert (ROOT / "data" / relative).is_file(), relative


"""判据 数据-117｜玩法组件

域：数据
规则来源：玩法域只装组件，每个组件必须有 组件.json 和读取规则
判什么：九个玩法域的组件数量与清单固定，所有组件路径非空。
不判什么：不判具体玩法逻辑。
覆盖：见 COVERS。
反例：玩法域多出无组件目录，或某组件读取路径为空。
"""
import json
from pathlib import Path

COVERS = ("data/玩法/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]

EXPECTED = {
    "查看与工具": 11,
    "修行": 5,
    "关系": 3,
    "行动": 7,
    "战斗": 2,
    "炼制": 3,
    "宗门": 11,
    "特殊地点": 5,
    "后台入口": 1,
}
#: 这些组件只是命令/页面入口，数据来自别的领域，读取规则应为空。
VIEW_ONLY = {
    "行路", "炼丹", "炼器", "阵法",
    "位置", "地图", "帮助", "查看", "种族", "纳戒", "装配台", "角色",
    "战报", "天道后台", "道侣培养",
}


def test_gameplay_component_inventory() -> None:
    root = ROOT / "data/玩法"
    for domain, expected in EXPECTED.items():
        components = tuple((root / domain).rglob("组件.json"))
        assert len(components) == expected, (domain, len(components), expected)
        for component in components:
            value = json.loads(component.read_text(encoding="utf-8"))
            rules = value.get("读取规则")
            assert isinstance(rules, list), component
            if value.get("组件") in VIEW_ONLY:
                assert rules == [], component
                continue
            assert rules, component
            for row in rules:
                assert str(row.get("路径") or "").strip(), component
    assert len(tuple((root).rglob("组件.json"))) == sum(EXPECTED.values())

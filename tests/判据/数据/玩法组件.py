"""判据 数据-133｜玩法组件

域：数据
规则来源：cmd 二级组件与 data/玩法 组件一一对应
判什么：两边组件集合完全相同；有规则目录的组件必须登记规则。
不判什么：不判具体玩法逻辑。
覆盖：见 COVERS。
反例：cmd 多一个使用组件而 data 没有，或规则仍散在物品/角色包里。
"""
import json
from pathlib import Path

COVERS = ("data/玩法/", "game/cmd/")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]

EXPECTED = {
    "查看与工具": 12,
    "修行": 6,
    "关系": 3,
    "行动": 7,
    "战斗": 2,
    "炼制": 3,
    "宗门": 10,
    "特殊地点": 5,
    "后台入口": 1,
}


def _cmd_components() -> set[str]:
    root = ROOT / "game/cmd"
    top = {path.name for path in root.iterdir() if path.is_dir() and not path.name.startswith("__")}
    result = set()
    for domain in top:
        for path in (root / domain).iterdir():
            if path.is_dir() and not path.name.startswith("__"):
                result.add(f"{domain}/{path.name}")
    return result


def test_gameplay_component_inventory() -> None:
    root = ROOT / "data/玩法"
    data_dirs = {
        path.parent.relative_to(root).as_posix()
        for path in root.rglob("组件.json")
    }
    assert data_dirs == _cmd_components(), (sorted(data_dirs - _cmd_components()), sorted(_cmd_components() - data_dirs))
    for domain, expected in EXPECTED.items():
        components = tuple((root / domain).rglob("组件.json"))
        assert len(components) == expected, (domain, len(components), expected)
        for component in components:
            value = json.loads(component.read_text(encoding="utf-8"))
            rules = value.get("读取规则")
            assert isinstance(rules, list), component
            if (component.parent / "规则").exists():
                assert rules, component
            for row in rules:
                path = str(row.get("路径") or "").strip()
                assert path, component
                assert path.startswith(f"玩法/{domain}/"), (component, path)
    assert len(data_dirs) == sum(EXPECTED.values())

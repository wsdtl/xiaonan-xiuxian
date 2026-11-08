"""判据 数据-113｜状态名称全局唯一

域：数据
规则来源：状态栏与战报按名称识别状态，同名会让来源、持续和效果串线。
判什么：全量战斗数据里，所有“添加状态”节点的状态名称不重复。
不判什么：不判状态数值、持续时间与叠加规则。
覆盖：data/战斗/。
反例：两张不同真意都添加名为“先手”的不同状态。
"""

import json
from pathlib import Path

COVERS = ("data/战斗/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def _status_names(value):
    if isinstance(value, dict):
        if value.get("能力") == "添加状态":
            body = value.get("状态")
            if isinstance(body, dict):
                name = str(body.get("名称") or "").strip()
                if name:
                    yield name
        for child in value.values():
            yield from _status_names(child)
    elif isinstance(value, list):
        for child in value:
            yield from _status_names(child)


def test_status_names_are_globally_unique() -> None:
    seen: dict[str, str] = {}
    duplicates: dict[str, list[str]] = {}
    for path in (ROOT / "data/战斗").rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        for name in _status_names(data):
            relative = str(path.relative_to(ROOT))
            if name in seen:
                duplicates.setdefault(name, [seen[name]]).append(relative)
            else:
                seen[name] = relative
    assert not duplicates, duplicates

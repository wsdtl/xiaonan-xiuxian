"""判据 数据-127｜状态定义唯一

域：数据
规则来源：状态栏与战报按名称识别状态，同名不同定义会让来源、持续和效果串线。
判什么：全量战斗数据里，普通状态同名同定义；公共控制同类型同机制，允许持续与强度实例参数不同。
不判什么：不判状态数值强弱与触发次数。
覆盖：data/战斗/。
反例：两张不同真意都叫“先手”，但属性、持续或层数不同。
"""

import json
from pathlib import Path

COVERS = ("data/战斗/", "data/物品/内容/丹药/战丹/")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def _status_definitions(value):
    if isinstance(value, dict):
        if value.get("能力") == "添加状态":
            body = value.get("状态")
            if isinstance(body, dict):
                name = str(body.get("名称") or "").strip()
                if name:
                    kind = str(body.get("控制类型") or "")
                    if kind:
                        assert name == kind, (name, kind)
                        assert not body.get("行动限制") and not body.get("监听"), body
                        yield name, json.dumps({"控制类型": kind}, ensure_ascii=False)
                    else:
                        yield name, json.dumps(body, ensure_ascii=False, sort_keys=True)
        for child in value.values():
            yield from _status_definitions(child)
    elif isinstance(value, list):
        for child in value:
            yield from _status_definitions(child)


def test_status_definitions_are_consistent() -> None:
    seen: dict[str, tuple[str, str]] = {}
    conflicts: dict[str, list[str]] = {}
    paths = [*(ROOT / "data/战斗").rglob("*.json"),
             *(ROOT / "data/物品/内容/丹药/战丹").rglob("*.json")]
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        relative = str(path.relative_to(ROOT))
        for name, signature in _status_definitions(data):
            previous = seen.get(name)
            if previous is None:
                seen[name] = (signature, relative)
            elif previous[0] != signature:
                conflicts.setdefault(name, [previous[1]]).append(relative)
    assert not conflicts, conflicts

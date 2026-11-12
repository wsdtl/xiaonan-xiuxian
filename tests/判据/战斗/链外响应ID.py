"""判据 战斗-174｜链外响应ID

域：战斗 / 监听
规则来源：链外来源只在事件当刻执行，响应链与结果窗口都不收它们（文档/设计/战斗规则总纲.md 12）
判什么：兵势、器律、战丹、战场环境与状态监听都不写响应ID。
不判什么：不判功法/真意的响应ID编号是否重复。
覆盖：data/物品/内容/、data/战斗/内容/战场环境/、game/core/character/service.py
反例：新写一条兵势或战丹监听，顺手带上响应ID。
"""
import json
from collections.abc import Mapping
from pathlib import Path

COVERS = (
    "data/物品/内容/",
    "data/战斗/内容/战场环境/",
    "game/core/character/service.py",
)
ALWAYS = False
AREAS = (
    Path("data/物品/内容/武器"),
    Path("data/物品/内容/器律"),
    Path("data/物品/内容/丹药"),
    Path("data/战斗/内容/战场环境"),
)


def _walk(node):
    if isinstance(node, Mapping):
        yield node
        for child in node.values():
            yield from _walk(child)
    elif isinstance(node, (list, tuple)):
        for child in node:
            yield from _walk(child)


def test_external_areas_do_not_declare_response_id() -> None:
    seen = 0
    for root in AREAS:
        for path in sorted(root.rglob("*.json")):
            body = json.loads(path.read_text(encoding="utf-8"))
            for node in _walk(body):
                if node.get("能力") != "监听事件":
                    continue
                seen += 1
                assert "响应ID" not in node, (path.name, node.get("事件"))
    assert seen >= 50, f"只扫到 {seen} 条链外监听，判据失去意义"


def test_status_listeners_do_not_declare_response_id() -> None:
    for path in sorted(Path("data").rglob("*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        for node in _walk(body):
            status = node.get("状态")
            if not isinstance(status, Mapping):
                continue
            for listener in status.get("监听") or ():
                if isinstance(listener, Mapping):
                    assert "响应ID" not in listener, path.name

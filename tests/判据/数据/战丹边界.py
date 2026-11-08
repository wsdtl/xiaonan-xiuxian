"""判据 数据-128｜战丹边界

域：数据
规则来源：战丹是战前寄存物，触发不进链，不复用监听响应字段
判什么：全部战丹的定向兽宝无最低品级；监听无响应ID/响应方式；战前状态存在。
不判什么：不判每颗战丹的绝境条件与效果强度。
覆盖：data/物品/内容/丹药/战丹/。
反例：战丹监听重新写响应ID，或定向兽宝重新带最低品级。
"""

import json
from pathlib import Path

COVERS = ("data/物品/内容/丹药/战丹/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_war_pills_keep_chain_external_shape() -> None:
    paths = sorted((ROOT / "data/物品/内容/丹药/战丹").glob("*.json"))
    assert paths
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        effect = data.get("使用效果") or {}
        assert effect.get("类型") == "寄存战丹", path
        status = effect.get("战前状态") or {}
        assert status.get("名称"), path
        for material in data.get("材料", []):
            if material.get("编号"):
                assert "最低品级" not in material, path
        for node in effect.get("监听", []):
            assert "响应ID" not in node, path
            assert "响应方式" not in node, path
            assert node.get("事件"), path
            if not node.get("条件"):
                assert node["事件"] in {"受到致命伤害", "死亡后"}, path

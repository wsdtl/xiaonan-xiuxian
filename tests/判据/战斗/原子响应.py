"""判据 战斗-124｜原子响应标记

域：战斗
规则来源：每个原子能力在定义里逐项标记是否开结果窗口
判什么：62个原子都有响应标记；效果原子为真，过程/组合/装配/条件为假。
不判什么：不判结果窗口实际触发与链结算。
覆盖：data/战斗/定义/原子能力.json、game/core/combat/schema.py。
反例：读取数值、选择目标被误标为开结果窗口。
"""
import json
from pathlib import Path

COVERS = ("data/战斗/定义/原子能力.json", "game/core/combat/schema.py")
ALWAYS = False

ROOT = Path(__file__).resolve().parents[3]
TRUE_ATOMS = {
    "取消事件", "修改事件数值", "修改事件标签", "修改事件目标", "修改判定",
    "修改归属", "修改战场规则", "修改战斗关联", "修改战术", "修改技能",
    "修改技能冷却", "修改构筑计量", "修改状态层数", "修改状态持续",
    "修改行动意图", "修改行动条", "切换形态", "复制技能", "复制状态",
    "复活", "恢复资源", "抵挡致命伤害", "支付代价", "添加状态", "移除状态",
    "设置资源", "转化事件", "转移伤害", "转移状态", "转移资源", "造成伤害",
    "消耗资源",
}


def test_atom_response_flags() -> None:
    rows = json.loads((ROOT / "data/战斗/定义/原子能力.json").read_text(encoding="utf-8"))
    assert len(rows) == 66
    opened = set()
    for name, value in rows.items():
        response = value.get("响应")
        assert isinstance(response, dict), name
        assert set(response) == {"开结果窗口"}, name
        assert isinstance(response["开结果窗口"], bool), name
        if response["开结果窗口"]:
            opened.add(name)
    assert opened == TRUE_ATOMS

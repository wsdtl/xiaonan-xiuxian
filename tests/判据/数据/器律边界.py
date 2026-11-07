"""判据 数据-120｜器律边界

域：数据
规则来源：器律是武器孔位上的链外常驻，不是主动/应对/应式
判什么：64 个器律只用固定规则根能力，不带响应ID/响应方式，器阶合法。
不判什么：不判监听触发频率与具体效果。
覆盖：data/物品/内容/器律/。
反例：器律重新带回响应ID或主动技能。
"""
import json
from pathlib import Path

COVERS = ("data/物品/内容/器律/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]
STAGES = {"灵器", "法器", "法宝", "后天灵宝"}


def test_law_is_chain_external_passive() -> None:
    paths = sorted((ROOT / "data/物品/内容/器律").rglob("*.json"))
    assert len(paths) == 64
    signatures = set()
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data.get("器阶") in STAGES, path
        abilities = [node for node in data.get("能力", []) if isinstance(node, dict)]
        assert abilities
        allowed = {
            "被动技能",
            "固定属性加成",
            "百分比加成",
            "属性转化",
            "属性溢出转化",
            "固定增伤",
            "固定破盾",
            "固定目标优先",
        }
        assert all(node.get("能力") in allowed for node in abilities), path
        signature = json.dumps(abilities, ensure_ascii=False, sort_keys=True)
        assert signature not in signatures, path
        signatures.add(signature)
        text = json.dumps(data, ensure_ascii=False)
        assert '"监听事件"' not in text, path
        assert '"响应ID"' not in text, path
        assert '"响应方式"' not in text, path
        assert '"主动技能"' not in text, path
        assert '"应对"' not in text, path
        assert '"应式"' not in text, path

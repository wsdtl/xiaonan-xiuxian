"""判据 数据-116｜战丹骨架

域：数据
规则来源：64 颗战丹用现有原子能力组合出 64 个不同效果骨架
判什么：触发、观察、条件、目标、效果序列、资源/状态/防御规则两两不同。
不判什么：不判数值强度与战斗平衡。
覆盖：data/物品/内容/丹药/战丹/。
反例：两颗战丹只换数值，骨架完全相同。
"""
import json
from pathlib import Path

COVERS = ("data/物品/内容/丹药/战丹/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def _targets(effect: dict) -> tuple[str, ...]:
    result = []
    branch = effect.get("目标分支") or {}
    for node in branch.get("分支", []) if isinstance(branch, dict) else []:
        result.append(str((node.get("目标") or {}).get("范围")))
    if not result and isinstance(effect.get("目标"), dict):
        result.append(str(effect["目标"].get("范围")))
    return tuple(result)


def _skeleton(data: dict) -> tuple:
    listener = (data["使用效果"]["监听"])[0]
    conditions = []
    for condition in listener.get("条件") or []:
        if isinstance(condition, dict):
            conditions.append(
                (
                    str(condition.get("能力")),
                    str((condition.get("左值") or {}).get("来源")),
                    str((condition.get("右值") or {}).get("百分比")),
                )
            )
    effects = []
    for effect in listener.get("效果") or []:
        if not isinstance(effect, dict):
            continue
        status = effect.get("状态") or {}
        effects.append(
            (
                str(effect.get("能力")),
                _targets(effect),
                str(effect.get("资源") or ""),
                str(status.get("名称") or ""),
                str(effect.get("防御规则") or ""),
                str(effect.get("方式") or ""),
            )
        )
    return (
        str(listener.get("事件")),
        str(listener.get("观察角色")),
        str(listener.get("阵营关系")),
        tuple(conditions),
        tuple(effects),
    )


def test_64_war_pills_have_unique_skeletons() -> None:
    paths = sorted((ROOT / "data/物品/内容/丹药/战丹").glob("*.json"))
    assert len(paths) == 64
    skeletons = []
    for path in paths:
        skeletons.append(_skeleton(json.loads(path.read_text(encoding="utf-8"))))
    assert len(set(skeletons)) == 64

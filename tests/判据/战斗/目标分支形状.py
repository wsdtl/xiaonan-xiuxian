"""判据 战斗-005｜目标分支形状

域：战斗
规则来源：game/core/combat 的目标分支契约
判什么：目标分支的节点形状必须合法。
不判什么：不判具体数值、平衡与卡面文案。
覆盖：见 COVERS。
反例：目标分支形状规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.目标分支 import *
from tests.支持.原测试.目标分支 import _branch, _FakeRuntime, _walk

COVERS = (
    "data/战斗/",
    "game/core/combat/",
)
ALWAYS = False


def test_target_branch_data_is_well_formed() -> None:
    seen = 0
    for path in DATA.rglob("*.json"):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for node in _walk(document):
            raw = node.get("目标分支")
            if not isinstance(raw, dict) or "分支" not in raw:
                continue
            seen += 1
            assert isinstance(raw, dict), path
            assert raw.get("方式") in {"顺序", "权重", "随机"}, path
            branches = raw.get("分支")
            assert isinstance(branches, list) and branches, path
            for branch in branches:
                assert isinstance(branch, dict), path
                assert "强度" not in branch, path
                target = branch.get("目标")
                assert isinstance(target, dict), path
                assert target.get("选择全部") is not True, path
                assert target.get("范围") not in {"全体", "任意"}, path
    assert seen >= 7

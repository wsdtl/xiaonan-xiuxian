"""判据 战斗-002｜分支顺序回退

域：战斗
规则来源：game/core/combat 的目标分支契约
判什么：分支按顺序判定，未命中时回退。
不判什么：不判具体数值、平衡与卡面文案。
覆盖：见 COVERS。
反例：分支顺序回退规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.目标分支 import *
from tests.支持.原测试.目标分支 import _branch, _FakeRuntime, _walk

COVERS = (
    "data/战斗/",
    "game/core/combat/",
)
ALWAYS = False


def test_branch_order_and_fallback() -> None:
    runtime = _FakeRuntime()
    context = SimpleNamespace(rng=random.Random(1))
    effect = {
        "目标分支": {
            "方式": "顺序",
            "分支": [
                _branch({"范围": "empty"}, condition=True),
                _branch({"范围": "其他己方"}, condition=True),
            ],
        }
    }
    chosen = runtime._choose_target_branch(context, None, None, effect, 0.0, {}, ())
    assert chosen is not None
    assert chosen[0]["目标"]["范围"] == "其他己方"
    assert "排除召唤物" not in chosen[1]

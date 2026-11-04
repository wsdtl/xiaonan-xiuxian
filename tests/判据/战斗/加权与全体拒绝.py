"""判据 战斗-002｜加权与全体拒绝

域：战斗
规则来源：game/core/combat 的目标分支契约
判什么：加权分支与全体目标互斥。
不判什么：不判具体数值、平衡与卡面文案。
覆盖：见 COVERS。
反例：加权与全体拒绝规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.目标分支 import *
from tests.支持.原测试.目标分支 import _branch, _FakeRuntime, _walk

COVERS = (
    "data/战斗/",
    "game/core/combat/",
)
ALWAYS = False


def test_branch_weighted_and_aoe_rejection() -> None:
    runtime = _FakeRuntime()
    context = SimpleNamespace(rng=random.Random(7))
    effect = {
        "目标分支": {
            "方式": "权重",
            "分支": [
                _branch({"范围": "其他己方"}, weight=1),
                _branch({"范围": "其他己方"}, weight=3),
            ],
        }
    }
    chosen = runtime._choose_target_branch(context, None, None, effect, 0.0, {}, ())
    assert chosen is not None

    with pytest.raises(ValueError):
        runtime._choose_target_branch(
            context,
            None,
            None,
            {
                "目标分支": {
                    "方式": "顺序",
                    "分支": [_branch({"范围": "全体", "选择全部": True})],
                }
            },
            0.0,
            {},
            (),
        )

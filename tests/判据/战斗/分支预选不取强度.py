"""判据 战斗-002｜分支预选不取强度

域：战斗
规则来源：game/core/combat 的目标分支契约
判什么：目标分支预选目标，不按强度取。
不判什么：不判具体数值、平衡与卡面文案。
覆盖：见 COVERS。
反例：分支预选不取强度规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.目标分支 import *
from tests.支持.原测试.目标分支 import _branch, _FakeRuntime, _walk

COVERS = (
    "data/战斗/",
    "game/core/combat/",
)
ALWAYS = False


def test_branch_preselects_target_without_strength() -> None:
    runtime = _FakeRuntime()
    seen = []

    class Catalog:
        @staticmethod
        def parse_node(value):
            return RuleNode("测试", "测试", "效果", value)

    def handler(context, source, target, effect, multiplier):
        seen.append((multiplier, context.target_override, effect["目标"]))
        return True

    runtime.catalog = Catalog()
    runtime._ability_handlers = {"测试": handler}
    context = SimpleNamespace(
        rng=random.Random(1),
        ability_depth=0,
        ability_handler_cache={},
        event_count=0,
        last_result={},
        effect_history=[],
        target_override=None,
        current_element_composition={"无相": 100},
        fighter_order={},
        action_progress={},
    )
    effect = {
        "能力": "测试",
        "目标分支": {
            "方式": "顺序",
            "分支": [
                {
                    "目标": {"范围": "其他己方", "数量": 1},
                }
            ],
        },
    }
    source = SimpleNamespace(id="source")
    target = SimpleNamespace(id="target")
    assert runtime._execute_mechanism(context, source, target, effect) is True
    assert seen
    multiplier, override, selected = seen[0]
    assert multiplier == 1.0
    assert override is not None and override[1][0].id == "target"
    assert selected is override[0]

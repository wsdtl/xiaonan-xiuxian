"""判据 战斗-004｜目标分支

域：战斗
规则来源：game/core/combat 的目标分支契约
判什么：支援效果必须有显式目标或目标分支；分支形状合法、按顺序回退、预选不取强度、加权与全体目标互斥。
不判什么：不判具体数值、平衡与卡面文案。
覆盖：见 COVERS。
反例：支援效果没有目标分支，或分支顺序/加权/全体规则被违反。
"""
from tests.支持.原测试.目标分支 import *
from tests.支持.原测试.目标分支 import _branch, _FakeRuntime, _walk

COVERS = (
    "data/战斗/",
    "game/core/combat/",
)
ALWAYS = False


def test_every_support_effect_has_explicit_target_or_branch() -> None:
    missing = []
    for path in DATA.rglob("*.json"):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for node in _walk(document):
            ability = node.get("能力")
            if not isinstance(ability, str) or ability not in {"恢复资源", "添加护盾", "复活"}:
                continue
            if "目标" not in node and "目标分支" not in node:
                missing.append(str(path))
    assert not missing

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

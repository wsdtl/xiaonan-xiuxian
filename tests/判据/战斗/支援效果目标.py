"""判据 战斗-002｜支援效果目标

域：战斗
规则来源：game/core/combat 的目标分支契约
判什么：每个支援效果必须有显式目标或目标分支。
不判什么：不判具体数值、平衡与卡面文案。
覆盖：见 COVERS。
反例：支援效果目标规则被违反，但当前检查未报错。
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

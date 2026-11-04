"""判据 查看-004｜血脉品级

域：查看
规则来源：当前代码行为与该领域测试
判什么：血脉生效判断/永久获得与可觉醒档位。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：血脉品级规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.查看 import _inspect

COVERS = (
    "game/cmd/",
    "game/features/chakan_wupin/",
)
ALWAYS = False


def test_bloodline_has_activation_and_effect_label(services) -> None:
    from game.cmd.查看与工具.查看.items import SectionInput, _bloodline_lines

    ordinary = _inspect(services, "古松血")
    ordinary_body = "\n".join(
        _bloodline_lines(
            SectionInput(ordinary.detail.fields, {}, ordinary.rendered, "")
        )
    )
    assert "生效判断：G1：75~100；G2：65~100" in ordinary_body
    assert "永久获得：血气上限+4" in ordinary_body

    outer = _inspect(services, "九幽冥体血")
    outer_body = "\n".join(
        _bloodline_lines(SectionInput(outer.detail.fields, {}, outer.rendered, ""))
    )
    assert "生效判断：G1+G6=99" in outer_body
    assert "永久获得：吸血率+15" in outer_body

def test_awakenable_bloodline_renders_tiers(services) -> None:
    result = _inspect(services, "810001")
    body = "\n".join(result.rendered)
    assert "气血 ≥70%：×1" in body
    assert "气血 <5%：×2.5" in body

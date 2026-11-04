"""判据 查看-001｜丹药品级

域：查看
规则来源：当前代码行为与该领域测试
判什么：丹药的品级算值与特殊丹无品级/使用地点。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：丹药品级规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.查看 import _inspect

COVERS = (
    "game/cmd/",
    "game/features/chakan_wupin/",
)
ALWAYS = False


def test_battle_pill_grade_scales_keeps_health(services) -> None:
    result = _inspect(services, "圣品一息续命丹")
    assert result.detail is not None
    preview = result.grade_previews[0]
    assert preview.name == "圣品"
    assert preview.multiplier == 2.0
    assert "保留血气60" in "\n".join(preview.rendered)

def test_breakthrough_pill_grade_scales_permanent(services) -> None:
    result = _inspect(services, "圣品聚血丹")
    assert result.detail is not None
    preview = result.grade_previews[0]
    effect = preview.fields["使用效果"]
    assert effect["永久属性"]["血气上限"] == 24

def test_special_pill_has_no_grade_and_location(services) -> None:
    result = _inspect(services, "160001")
    assert result.detail is not None
    assert result.detail.fields.get("无品级") is True
    assert result.use_location == "妇产科医院"
    assert result.use_purposes == ("生育", "求子")

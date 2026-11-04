"""判据 查看-002｜阵法品级

域：查看
规则来源：当前代码行为与该领域测试
判什么：阵法逐品级预览与承载信息。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：阵法品级规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.查看 import _inspect

COVERS = (
    "game/cmd/",
    "game/features/chakan_wupin/",
)
ALWAYS = False


def test_formation_previews_all_five_grades(services) -> None:
    result = _inspect(services, "530001")
    assert result.detail is not None
    assert [preview.name for preview in result.grade_previews] == [
        "黄品",
        "玄品",
        "地品",
        "天品",
        "圣品",
    ]
    assert all(preview.quantity == 0 for preview in result.grade_previews)
    assert any("承载" in line for line in result.grade_previews[0].extra_lines)

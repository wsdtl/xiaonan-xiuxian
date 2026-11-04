"""判据 查看-003｜意境品级

域：查看
规则来源：当前代码行为与该领域测试
判什么：意境九阶展示与增幅。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：意境品级规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.查看 import _inspect

COVERS = (
    "game/cmd/",
    "game/features/chakan_wupin/",
)
ALWAYS = False


def test_yijing_renders_all_nine_tiers(services) -> None:
    from game.cmd.查看与工具.查看.items import SectionInput, _yijing_lines

    result = _inspect(services, "630001")
    body = "\n".join(
        _yijing_lines(SectionInput(result.detail.fields, {}, result.rendered, ""))
    )
    assert "1阶：" in body
    assert "9阶：" in body
    assert "每阶增幅：" in body
    assert "再增强一档" not in body
    assert " \n7阶效果：" in body
    assert " \n8阶效果：" in body
    assert " \n9阶效果：" in body
    assert "0.5倍威力" in body

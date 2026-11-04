"""判据 查看-005｜卡片展示

域：查看
规则来源：当前代码行为与该领域测试
判什么：构筑/敌人/卡面/种族行转成命令。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：卡片展示规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.查看 import _inspect

COVERS = (
    "game/cmd/",
    "game/features/chakan_wupin/",
    "data/世界/内容/人物/",
    "data/世界/内容/敌人/",
)
ALWAYS = False


def test_build_detail_cards_are_commands(services) -> None:
    from game.cmd.查看与工具.查看.reply import inspection

    result = _inspect(services, "占位构筑001")
    message = inspection(result, "", ())
    section = next(
        block
        for block in message.document.blocks
        if "".join(getattr(span, "value", "") for span in getattr(block, "title", ()))
        == "详情"
    )
    commands = [
        getattr(span, "command", "")
        for line in section.lines
        for span in line.content
        if getattr(span, "command", "")
    ]
    assert "查看 占位功法一" in commands
    assert "查看 人族" in commands

def test_enemy_build_cards_are_commands(services) -> None:
    from game.cmd.查看与工具.查看.reply import inspection
    from game.features.chakan_wupin import ItemInspectionResult

    feature = services.features.chakan_wupin
    detail = feature.inspect_enemy("敌·陆清野")
    assert detail is not None
    result = ItemInspectionResult(
        "敌·陆清野",
        detail=detail,
        related_details=feature.related_details(detail),
    )
    message = inspection(result, "", ())
    section = next(
        block
        for block in message.document.blocks
        if "".join(getattr(span, "value", "") for span in getattr(block, "title", ()))
        == "记载"
    )
    commands = [
        getattr(span, "command", "")
        for line in section.lines
        for span in line.content
        if getattr(span, "command", "")
    ]
    assert "查看 占位构筑001" in commands
    assert "查看 占位功法一" in commands
    assert "查看 人族" in commands

def test_card_capability_labels_are_domain_named() -> None:
    from game.cmd.查看与工具.查看.reply import _card_heading

    assert _card_heading("主动：", "功法") == "⚔️ 功法主动能力："
    assert _card_heading("被动：", "真意") == "🛡️ 真意被动能力："
    assert _card_heading("常驻：", "气机") == "♾️ 气机常驻能力："
    assert _card_heading("契合：", "气机") == "♾️ 气机常驻能力："

def test_enemy_race_line_becomes_command() -> None:
    from types import SimpleNamespace

    from game.cmd.查看与工具.查看.reply import _linked_line

    content = _linked_line("种族：人族", SimpleNamespace(section="敌人"))
    assert content is not None
    assert any(getattr(span, "command", "") == "查看 人族" for span in content)

    location = _linked_line("使用地点：妇产科医院", SimpleNamespace(section="丹药"))
    assert location is not None
    assert any(
        getattr(span, "command", "") == "去 妇产科医院" for span in location
    )

    cards = _linked_line(
        "功法（2）：占位功法一、占位功法二", SimpleNamespace(section="构筑")
    )
    assert cards is not None
    assert [
        getattr(span, "command", "") for span in cards if getattr(span, "command", "")
    ] == ["查看 占位功法一", "查看 占位功法二"]

"""判据 玩法-002｜战报直链

域：玩法/探险
规则来源：探险结算文本与战报路由
判什么：结算里有战报编号时，文本给出可直接打开的战报链接。
不判什么：不判战报页面内容、历史战报命令与奖励数值。
覆盖：见 COVERS。
反例：有 battle_report_ids 却只输出编号文本。
"""
from tests.支持.原测试.探险文本 import *
from tests.支持.原测试.探险文本 import _settlement

COVERS = (
    "game/core/exploration/",
    "game/cmd/行动/探险/",
)
ALWAYS = False


def test_settlement_lists_direct_report_links(services) -> None:
    feature = services.features.tanxian
    value = replace(
        _settlement(),
        battle_report_ids=("explore-session-01", "explore-session-02"),
    )
    message = settlement_summary(feature.copy(), feature, value)
    urls = [
        getattr(span, "url", "")
        for block in message.document.blocks
        for line in getattr(block, "lines", ())
        for span in line.content
        if getattr(span, "url", "")
    ]
    assert any("explore-session-01" in url for url in urls)
    assert any("explore-session-02" in url for url in urls)

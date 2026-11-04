"""判据 展示-001｜名称链接

域：展示
规则来源：game/cmd/presentation.py 的 linked_name_line
判什么：实体名在文本里出现时转成“查看 <名称>”命令，原文其余部分保持不变。
不判什么：不判页面样式、按钮排版与命令可用性。
覆盖：见 COVERS。
反例：实体名仍以纯文本输出，没有 CommandLink。
"""
from tests.支持.原测试.展示来源 import *

COVERS = (
    "game/cmd/presentation.py",
    "message/",
)
ALWAYS = False


def test_linked_name_line_turns_name_into_command() -> None:
    parts = linked_name_line("赠予 \u0000 一株", "云参")
    links = [part for part in parts if isinstance(part, CommandLink)]
    assert [link.command for link in links] == ["查看 云参"]
    rendered = "".join(
        "".join(span.value for span in part.label)
        if isinstance(part, CommandLink)
        else part.value
        for part in parts
    )
    assert rendered == "赠予 云参 一株"

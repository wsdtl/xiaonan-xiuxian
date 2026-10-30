from game.features.wangye import WangyeFeature
from launch.paths import public_url
from message import DocumentMessage, M


def notice(feature: WangyeFeature, enabled: bool) -> DocumentMessage:
    """开关回执：状态那行做成一枚分支按钮（点了回二选一菜单，只填入）。"""

    return (
        M.document()

        .section(feature.copy('公开', '标题'), icon='game.spark')
        .line(
            M.command(
                feature.copy('公开', '开启' if enabled else '关闭'),
                '网页资源关闭|网页资源公开',
            )
        )
        .build()
    )


def error(feature: WangyeFeature, message: str) -> DocumentMessage:
    return (
        M.document()
        .section(feature.copy('错误', '标题'), icon='game.pin_doc')
        .line(M.status('没有改成', tone='danger'), ' ', message)
        .build()
    )


def tool_list(feature: WangyeFeature, enabled: bool) -> DocumentMessage:
    """全部网页工具：名称是可点链接，开关是全局的。"""

    page = feature.tool_page()
    builder = (
        M.document()
        .section(page.title, icon='game.tools')
        .small(page.intro)
    )
    for group in page.groups:
        builder.section(group.name, icon='game.spark')
        for tool in group.tools:
            builder.line(
                M.link(tool.name, public_url(tool.page)),
                ' · ',
                tool.summary,
            )
    builder.section(page.switch_title, icon='game.spark')
    builder.field(
        '当前',
        M.status(
            page.public_label if enabled else page.closed_label,
            tone='positive' if enabled else 'muted',
        ),
    )
    builder.line(
        M.command('网页资源公开', '网页资源公开'),
        '  ',
        M.command('网页资源关闭', '网页资源关闭'),
    )
    return builder.build()


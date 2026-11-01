"""意境命令回复构造。"""

from __future__ import annotations

from message import DocumentMessage, M


def _route_line(feature, route, cap: int) -> str:
    """一行一路：点过的印阶与下一阶还差多少，没点过的印点它要多少道行。"""

    if not route.tier:
        return feature.page_copy(
            "未点行", {"名称": route.name, "道行": route.next_cost}
        )
    if route.tier >= 9:
        return feature.page_copy(
            "已满行", {"名称": route.name, "阶": route.tier}
        )
    if route.tier >= cap:
        return feature.page_copy(
            "到上限行", {"名称": route.name, "阶": route.tier, "上限": cap}
        )
    if route.missing:
        return feature.page_copy(
            "还差行",
            {
                "名称": route.name,
                "阶": route.tier,
                "下一阶": route.tier + 1,
                "差": route.missing,
            },
        )
    return feature.page_copy(
        "可点行",
        {"名称": route.name, "阶": route.tier, "下一阶": route.tier + 1},
    )


def yijing_view(feature, view) -> DocumentMessage:
    """`意境` 的回复：六条路各自的阶与六路共享的道行。"""

    builder = M.document()
    builder.section(feature.page_copy("标题"), icon="game.seed")
    builder.row(
        (feature.page_copy("道行"), view.points),
        (feature.page_copy("阶上限"), f"{view.cap} {feature.page_copy('阶')}"),
    )
    for index, route in enumerate(view.routes, start=1):
        builder.item(index, _route_line(feature, route, view.cap))
    builder.line(feature.page_copy("用法"))
    return builder.build()


def yijing_pointed(feature, view, content_id: str) -> DocumentMessage:
    """点阶成功的回复：只印刚点的那一路，外加共享的道行。"""

    route = next(item for item in view.routes if item.content_id == content_id)
    builder = M.document()
    builder.section(route.name, icon="game.manual")
    builder.row(
        (feature.page_copy("阶"), f"{route.tier} / {view.cap}"),
        (feature.page_copy("道行"), view.points),
    )
    if route.tier >= 9:
        builder.line(feature.page_copy("点阶已满"))
    elif route.next_cost and route.missing:
        builder.line(
            feature.page_copy(
                "点阶还差", {"下一阶": route.tier + 1, "差": route.missing}
            )
        )
    elif route.next_cost:
        builder.line(feature.page_copy("点阶可点", {"下一阶": route.tier + 1}))
    else:
        builder.line(feature.page_copy("点阶到上限", {"上限": view.cap}))
    return builder.build()


def yijing_refused(feature, reason: str) -> DocumentMessage:
    """被拒的回复（理由用人物核心给出的原文）。"""

    return (
        M.document()
        .section(feature.page_copy("标题"), icon="game.pin_doc")
        .line(reason)
        .build()
    )

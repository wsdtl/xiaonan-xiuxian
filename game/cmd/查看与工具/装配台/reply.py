"""装配台消息的纯展示适配。"""
from ...presentation import error_document
from game.features.zhuangpei import ZhuangpeiResult
from message import Action, DocumentMessage, M


def entry(copy: dict, url: str) -> DocumentMessage:
    return (M.document().section("工具").line(copy["说明"])
            .line(copy["公开说明"]).line(copy["导入说明"])
            .line(M.link(copy["入口"], url))
            .action(Action("assembly.open", copy["入口"], url, behavior="link")).build())


def scheme(title: str, value: ZhuangpeiResult) -> DocumentMessage:
    builder = M.document().section("整套装配")
    for index, line in enumerate(value.lines or ("所有槽位为空",), start=1):
        label, separator, body = line.partition("：")
        if separator:
            builder.item(index, body, f"（{label}）")
        else:
            builder.item(index, line)
    if value.replayed:
        builder.line("这次是重复请求，没有重复消耗库存")
    builder.line("装配码（点一下即可导入，也可以复制）：")
    return builder.line(M.command(value.code, f"导入装配 {value.code}")).build()


def notice(text: str) -> DocumentMessage:
    return M.document().section("公开清单").line(text).build()


def error(text: str, next_step: str = "") -> DocumentMessage:
    return error_document(
        "导入装配失败",
        "game.pin_doc",
        "失败",
        text,
        hint=next_step,
    )

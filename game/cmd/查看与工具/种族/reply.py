"""种族图鉴回复构造。"""

from __future__ import annotations

from game.features.zhongzu import RaceEntry, RaceOverview, ZhongzuCopy
from message import Action, DocumentMessage, M


def _text(copy: ZhongzuCopy, section: str, key: str) -> str:
    return copy.text[section][key]


def page(copy: ZhongzuCopy, overview: RaceOverview, index: int) -> DocumentMessage:
    """一页一个编号区间：区间名 + 该页全部种族 + 提示。"""

    lineage = overview.lineages[index - 1]
    builder = M.document()
    total_pages = len(overview.lineages)
    title = lineage.name
    if total_pages > 1:
        title += " · " + _text(copy, "总览", "页码").format_map(
            {"当前页": index, "总页数": total_pages}
        )
    builder.section(title, icon="game.role")
    if index == 1:
        builder.line(_text(copy, "总览", "引言").format_map(
            {"总数": overview.total, "页数": len(overview.lineages)}
        ))
    races = tuple(lineage.races)
    column_width = max((len(race.name) for race in races), default=0)
    for start in range(0, len(races), 3):
        parts: list[object] = []
        for slot, race in enumerate(races[start : start + 3]):
            if slot:
                parts.append("　　")
            parts.append(M.command(race.name, f"种族 {race.name}"))
            if column_width > len(race.name):
                parts.append("　" * (column_width - len(race.name)))
            if race.tiers:
                parts.append(" · " + "/".join(race.tiers))
        builder.line(*parts)
    # 整句提示用正文行：一是 small 会被推进公式（不渲染公式的客户端会露出 LaTeX 源码），
    # 二是 note 渲染成第 1 层无冒号的行，会被「空栏目」判据当成栏目标题。
    builder.line(_text(copy, "总览", "提示"))
    total = len(overview.lineages)
    actions: list[Action] = []
    if index > 1:
        actions.append(
            Action("zhongzu.previous", "上一页", f"种族 {index - 1}",
                   behavior="callback", style="secondary")
        )
    if index < total:
        actions.append(
            Action("zhongzu.next", "下一页", f"种族 {index + 1}",
                   behavior="callback", style="secondary")
        )
    if actions:
        builder.actions(actions)
    return builder.build()


def detail(copy: ZhongzuCopy, race: RaceEntry, baike_url: str = "") -> DocumentMessage:
    """单个种族详情：基础事实 + 天生规则 + 说明，全部来自登记表。"""

    builder = M.document()
    # 卡面不印编号；标题就是族名。
    builder.section(
        _text(copy, "详情", "标题").format_map({"种族": race.name}),
        icon="game.role",
    )
    if race.tiers:
        builder.field(_text(copy, "详情", "档次"), "/".join(race.tiers))
    builder.field(
        _text(copy, "详情", "寿元"), M.text(f"×{race.lifespan:g}", tone="emphasis")
    )
    builder.section(_text(copy, "详情", "天生规则"), icon="game.manual")
    if race.cost:
        builder.line(_text(copy, "详情", "本相代价").format_map({
            "本相": _text(copy, "详情", "规则分隔").join(race.benefits),
            "代价": race.cost,
        }))
    else:
        builder.line(race.flavor)
    _append_baike(builder, baike_url, race.number)
    return builder.build()


def _append_baike(builder, base_url: str, number: str) -> None:
    """百科入口：无边框超链接 + 一个直接开链接的按钮，与「查看」回复同一套。"""

    if not base_url or not number:
        return
    url = f"{base_url}?q={number}"
    builder.action(Action("baike.open", "打开百科", url, behavior="link"))


def missing(copy: ZhongzuCopy, query: str) -> DocumentMessage:
    """按编号和名字都找不到时给出的回执。"""

    return (
        M.document()
        .section(_text(copy, "详情", "基础"), icon="game.pin_doc")
        .line(M.status("未找到", tone="danger"), " ", _text(copy, "错误", "未找到").format_map({"查询": query}))
        .build()
    )


def invalid_page(copy: ZhongzuCopy, overview: RaceOverview) -> DocumentMessage:
    """页码超出总页数时给出的回执。"""

    return (
        M.document()
        .section(_text(copy, "总览", "标题"), icon="game.pin_doc")
        .line(M.status("页码有误", tone="warning"), " ", _text(copy, "错误", "页码有误").format_map(
            {"总页数": len(overview.lineages)}
        ))
        .build()
    )


__all__ = ["detail", "invalid_page", "missing", "page"]

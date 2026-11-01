"""命令回复共用的轻量展示格式。

只管**消息**：看板页面的响应头与 JSON 失败回执住在 game/cmd/site.py，
这样任何 reply.py 导入本模块时都不会被拖上 fastapi。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta


def natural_deadline(value: datetime) -> str:
    """用玩家习惯的日期表达展示活动截止时间。"""

    local = value.astimezone()
    today = datetime.now(local.tzinfo).date()
    if local.date() == today:
        prefix = "今日"
    elif local.date() == today + timedelta(days=1):
        prefix = "明日"
    else:
        prefix = f"{local.month}月{local.day}日"
    return f"{prefix} {local:%H:%M}"


def span(start: datetime, end: datetime) -> str:
    """一段活动的**总用时**——启程卡印这个：比绝对时刻直观，也与进度卡的「剩余时间」同单位。"""

    return duration(int(max(0.0, (end - start).total_seconds())))


def duration(seconds: int) -> str:
    minutes, remainder = divmod(max(0, seconds), 60)
    if not minutes:
        return f"{remainder}秒"
    if not remainder:
        return f"{minutes}分钟"
    return f"{minutes}分{remainder}秒"


def candidate_lines(
    builder: object,
    *,
    title: str,
    entries: Sequence[tuple[str, str, str]],
    footer: str,
) -> None:
    """把「候选丹药」一节铺进卡片：丹名是无边框按钮（名字只作显示、句柄用编号）。

    放 `line` 的槽位、不放 `field` 的标签位——后者会把 CommandLink 打回 repr。
    人物培养与道侣培养共用这一段，只有标题/条目/尾注由各自的数据集给。
    """

    from message import M

    builder.section(title, icon="game.success")
    for name, command, detail in entries:
        builder.line(M.command(name, command), " ", M.text(detail, tone="muted"))
    builder.small(footer)


def sentence(value: object) -> str:
    text = str(value or "").strip()
    if not text or text[-1] in "。！？!?":
        return text
    return text + "。"


def format_lines(builder: object, text: object) -> str:
    """把一个「多用法」的格式文案铺成多行，并返回首个用法。

    渲染器会把单个字符串里的换行拍平，所以多用法**只能一行一句**地放；
    数据里约定用 ` / ` 分隔不同用法（用法内部仍用 `|` 表示二选一、`[]` 表示可选）。
    """

    parts = [part.strip() for part in str(text or "").split(" / ") if part.strip()]
    if not parts:
        return ""
    line = getattr(builder, "line")
    line(parts[0])
    for part in parts[1:]:
        line("　" + part)
    return parts[0]


def linked_name_line(text: str, name: str, command: str | None = None) -> tuple:
    """把模板里已经用 `\\u0000` 标出的名字换成无边框命令。"""

    from message import M

    marker = "\u0000"
    head, _, tail = text.partition(marker)
    return (
        *M.text(head),
        M.command(name, command or f"查看 {name}"),
        *M.text(tail),
    )


def error_document(
    title: str,
    icon: str,
    status: str,
    message: object,
    *,
    tone: str = "danger",
    hint: object = "",
    actions: object = (),
    render: object = None,
    status_in_title: bool = True,
) -> object:
    """失败回执的统一形状：一节标题 + 一行状态 + 逐行铺开的说明。

    命令层三十多个 error 回执形状完全一样，只差标题/图标/状态词/说明四件东西；
    收成一处后改一处即改全体（纯去重，行为不变）。`format_lines` 把多用法文案一行一句铺开。
    """

    from message import M

    short_status = status
    for prefix in ("切磋", "宗门战", "炼丹", "炼器", "炼阵", "探险", "交易", "托管", "闭关", "采药", "采矿", "服丹"):
        if short_status.startswith(prefix) and len(short_status) > len(prefix):
            short_status = short_status[len(prefix):]
            break
    if status_in_title and short_status and short_status not in title:
        heading = f"{title}: {short_status}"
    else:
        heading = title
    builder = M.document().section(heading, icon=icon)
    if not status_in_title and status:
        builder.line(M.status(status, tone=tone))
    format_lines(builder, message)
    # 泛化的「发查看帮助」尾注统一不再显示：具体帮助按钮就在卡底，正文不再重复。
    if hint and (
        "查看帮助" in str(hint) or "写法见帮助按钮" in str(hint)
    ):
        hint = ""
    # 尾注：撞墙时补一句「要查写法就发查看帮助」。正文已经是这句就别印两遍（同一句话印两遍就是零信息）。
    if hint and str(hint) not in str(message):
        builder.small(hint)
    if actions:
        from game.cmd.actions import message_actions

        builder.actions(message_actions(actions))
    # 需要往失败卡里补内容的调用方（例如突破失败时列出全部候选丹）在这里追加，
    # 形状仍然只有这一处定义。
    if render is not None:
        render(builder)
    return builder.build()


__all__ = [
    "candidate_lines",
    "duration",
    "error_document",
    "format_lines",
    "linked_name_line",
    "natural_deadline",
    "sentence",
]

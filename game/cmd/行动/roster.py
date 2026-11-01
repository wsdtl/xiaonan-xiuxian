"""活动回包共用的人物名册展示：开始/结算头与 2–3 人压缩区。"""

from __future__ import annotations

from dataclasses import dataclass

from message import M


@dataclass(frozen=True)
class RosterEntry:
    name: str
    companion: str = ""
    detail: tuple[object, ...] = ()


def roster_row(
    participant_label: str,
    companion_label: str,
    participants: int,
    companions: int,
) -> tuple[tuple[str, int], tuple[str, int]]:
    """固定两字段名册：参与用户 + 同行道侣。"""

    return (
        (participant_label, participants),
        (companion_label, companions),
    )


def compact_roster(
    builder: object,
    title: str,
    companion_label: str,
    entries: tuple[RosterEntry, ...],
) -> None:
    """2–3 人压缩区：名字一行、道侣一行、关键状态一行。"""

    builder.section(title, icon="game.role")
    for entry in entries:
        builder.line(M.command(entry.name, f"查看 {entry.name}"))
        if entry.companion:
            builder.line(
                f"{companion_label}：",
                M.command(entry.companion, f"查看 {entry.companion}"),
            )
        if entry.detail:
            builder.line(*entry.detail)


__all__ = ["RosterEntry", "compact_roster", "roster_row"]

"""存档一致性检查的公开结果。"""

from dataclasses import dataclass

from plugins.xiuxian.game.core.database import DatabaseError


@dataclass(frozen=True)
class SaveIntegrityIssue:
    game_user_id: str
    code: str


@dataclass(frozen=True)
class SaveIntegrityReport:
    errors: tuple[SaveIntegrityIssue, ...] = ()
    warnings: tuple[SaveIntegrityIssue, ...] = ()


class SaveIntegrityError(DatabaseError):
    """事务触及不一致的存档记录。"""

    def __init__(self, report: SaveIntegrityReport) -> None:
        self.report = report
        details = "、".join(
            f"{issue.game_user_id} ({issue.code})" for issue in report.errors
        )
        super().__init__(f"存档一致性错误：{details}")

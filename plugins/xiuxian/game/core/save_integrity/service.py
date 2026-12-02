"""检查持久存档的不变量，拦截会触及或产生异常的空间事务。"""

from collections.abc import Iterable
from pathlib import Path

from plugins.xiuxian.game.core.database import (
    DatabaseError,
    DatabaseMutation,
    DatabaseService,
    LocationMutation,
    SpatialFactsReader,
    StateMutation,
    StoredSpatialFacts,
    TransactionCommand,
    iter_saved_spatial_facts,
)
from launch.log import logger

from .contracts import SaveIntegrityError, SaveIntegrityIssue, SaveIntegrityReport


_log = logger.bind(source="存档一致性", save_integrity=True)


class SaveIntegrityService:
    def __init__(self, database: DatabaseService) -> None:
        self._database = database

    def initialize(self) -> SaveIntegrityReport:
        report = _inspect(self._database.path, "启动检查")
        self._database.set_transaction_validator(self._validate_transaction)
        return report

    @staticmethod
    def inspect_backup(path: str | Path) -> SaveIntegrityReport:
        return _inspect(path, "备份检查")

    @staticmethod
    def accept_backup(path: str | Path) -> bool:
        return not SaveIntegrityService.inspect_backup(path).errors

    def _validate_transaction(
        self,
        command: TransactionCommand,
        operations: tuple[DatabaseMutation, ...],
        read: SpatialFactsReader,
        after_writes: bool,
    ) -> None:
        users = {
            operation.game_user_id
            for operation in operations
            if (
                isinstance(operation, LocationMutation)
                and (not after_writes or not operation.check_only)
            ) or _changes_character_presence(operation)
        }
        if not users:
            return
        report = _report(read(tuple(sorted(users))))
        if report.errors:
            _log_report(
                report,
                "事务写入后" if after_writes else "事务写入前",
                command.request_id,
            )
            raise SaveIntegrityError(report)


def _changes_character_presence(operation: DatabaseMutation) -> bool:
    return (
        isinstance(operation, StateMutation)
        and operation.state_type == "character"
        and operation.state_key == "main"
        and not operation.check_only
        and (operation.expected_version == 0 or operation.value is None)
    )


def _inspect(path: str | Path, phase: str) -> SaveIntegrityReport:
    try:
        report = _report(iter_saved_spatial_facts(path))
    except (DatabaseError, OSError, ValueError, TypeError) as exc:
        _log.error("{}失败，存档={}，错误={}", phase, path, exc)
        raise
    _log_report(report, phase, str(path))
    return report


def _report(facts: Iterable[StoredSpatialFacts]) -> SaveIntegrityReport:
    errors = []
    warnings = []
    for row in facts:
        user = row.game_user_id
        if row.state_keys is None:
            errors.append(SaveIntegrityIssue(user, "invalid_persistent_state"))
        else:
            has_character = "character/main" in row.state_keys
            if has_character and not row.has_location:
                errors.append(SaveIntegrityIssue(user, "character_without_location"))
            if row.has_location and not has_character:
                errors.append(SaveIntegrityIssue(user, "location_without_character"))
        if row.has_space and not row.has_location:
            errors.append(SaveIntegrityIssue(user, "space_without_location"))
        if not row.valid_space:
            errors.append(SaveIntegrityIssue(user, "invalid_space"))
        if row.has_location and not row.has_space:
            warnings.append(SaveIntegrityIssue(user, "location_without_space"))
    return SaveIntegrityReport(tuple(errors), tuple(warnings))


def _log_report(report: SaveIntegrityReport, phase: str, context: str) -> None:
    for issue in report.errors:
        _log.error("{}发现存档错误，账号={}，代码={}，来源={}",
                   phase, issue.game_user_id, issue.code, context)
    for issue in report.warnings:
        _log.warning("{}发现兼容记录，账号={}，代码={}，来源={}",
                     phase, issue.game_user_id, issue.code, context)

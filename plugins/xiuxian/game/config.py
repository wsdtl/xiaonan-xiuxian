"""从框架自定义项中解释游戏自身配置。"""

from __future__ import annotations

import os

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from launch import config


class CustomConfigSource(Protocol):
    """游戏配置只依赖框架公开的自定义项读取能力。"""

    base_dir: Path

    def get(self, name: str, default: str = "") -> str: ...


@dataclass(frozen=True)
class GameDatabaseConfig:
    """游戏**资产库**配置（玩家事实：纳戒、道藏、资粮、阵藏…）。"""

    path: Path
    busy_timeout_ms: int


@dataclass(frozen=True)
class GameRuntimeLogConfig:
    """游戏非资产库配置，供事务流水和战报使用。"""

    path: Path
    busy_timeout_ms: int


@dataclass(frozen=True)
class GameConfig:
    database: GameDatabaseConfig
    runtime_log: GameRuntimeLogConfig


def load_game_config(source: CustomConfigSource = config) -> GameConfig:
    """读取并校验游戏自定义配置，不向框架注册业务字段。"""

    database = GameDatabaseConfig(
        path=_custom_path(source, "DATABASE_PATH", "database/game.db"),
        busy_timeout_ms=_require_positive_int(source, "DATABASE_BUSY_TIMEOUT_MS", 5000),
    )
    runtime_log = GameRuntimeLogConfig(
        path=_custom_path(
            source, "RUNTIME_LOG_DATABASE_PATH", "database/runtime_log.db"
        ),
        busy_timeout_ms=_require_positive_int(
            source, "RUNTIME_LOG_BUSY_TIMEOUT_MS", 5000
        ),
    )
    return GameConfig(database=database, runtime_log=runtime_log)


def _custom_path(source: CustomConfigSource, name: str, default: str) -> Path:
    raw = (source.get(name, default) or default).strip()
    path = Path(raw).expanduser()
    return path if path.is_absolute() else source.base_dir / path


def _require_positive_int(source: CustomConfigSource, name: str, default: int) -> int:
    raw = (source.get(name, str(default)) or str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name } 必须是整数") from exc
    if value < 1:
        raise ValueError(f"{name } 必须大于 0")
    return value


game_config = load_game_config()


__all__ = [
    "GameConfig",
    "GameDatabaseConfig",
    "GameRuntimeLogConfig",
    "game_config",
    "load_game_config",
]

#: 正式存档的固定位置（相对项目根）；测试/脚本禁止直连。
_PROTECTED_SAVE_RELATIVE = (
    "database/game.db",
    "database/runtime_log.db",
    "plugins/xiuxian/database/game.db",
    "plugins/xiuxian/database/runtime_log.db",
)


def protected_save_paths() -> tuple[Path, ...]:
    """正式存档绝对路径；组件模式同时保护组件数据库。"""

    paths = [(config.base_dir / item).resolve() for item in _PROTECTED_SAVE_RELATIVE]
    try:
        from .paths import current, is_configured

        if is_configured():
            paths.extend(
                [current().database_path.resolve(), current().runtime_log_path.resolve()]
            )
    except Exception:
        pass
    return tuple(dict.fromkeys(paths))


def is_protected_save(path: Path | str) -> bool:
    """这个路径是不是正式存档。"""

    return Path(path).expanduser().resolve() in protected_save_paths()


def ensure_test_database(path: Path | str, *, label: str = "游戏库") -> None:
    """测试模式下拒绝指向正式存档；正常启动不调用这条路径。"""

    if os.environ.get("GAME_TEST_MODE") != "1":
        return
    if is_protected_save(path):
        raise RuntimeError(
            f"{label}指向正式存档（{path}）：GAME_TEST_MODE=1 时禁止使用正式库，"
            "请把 DATABASE_PATH / RUNTIME_LOG_DATABASE_PATH 指到 _输出/临时 下。"
        )

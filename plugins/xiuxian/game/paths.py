"""xiuxian 运行期路径：由组件 setup 注入。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from launch.config import config


@dataclass(frozen=True)
class GamePaths:
    plugin: str
    data_dir: Path
    database_path: Path
    runtime_log_path: Path
    static_dir: Path
    templates_root: Path


def default_paths() -> GamePaths:
    """组件本地资源优先；根目录只作为旧工作区的最后回退。"""

    component_root = config.base_dir / "plugins" / "xiuxian"
    root_data = config.base_dir / "data"
    root_static = config.base_dir / "static"
    root_database = config.base_dir / "database"
    data_dir = component_root / "data" if (component_root / "data").is_dir() else root_data
    static_dir = (
        component_root / "static"
        if (component_root / "static").is_dir()
        else root_static
    )
    database_path = (
        component_root / "database" / "game.db"
        if (component_root / "database").is_dir()
        else root_database / "game.db"
    )
    runtime_log_path = (
        component_root / "database" / "runtime_log.db"
        if (component_root / "database").is_dir()
        else root_database / "runtime_log.db"
    )
    return GamePaths(
        plugin="xiuxian",
        data_dir=data_dir,
        database_path=database_path,
        runtime_log_path=runtime_log_path,
        static_dir=static_dir,
        templates_root=config.base_dir / "plugins",
    )


_current: GamePaths = default_paths()
_configured = False


def current() -> GamePaths:
    return _current


def static_path(*parts: str) -> Path:
    """读取修仙插件自己的静态资源。"""

    return current().static_dir.joinpath(*parts)


def is_configured() -> bool:
    return _configured


def set_current(paths: GamePaths) -> None:
    if not isinstance(paths, GamePaths):
        raise TypeError("set_current 只接受 GamePaths")
    global _current, _configured
    _current = paths
    _configured = True


def reset_current() -> None:
    global _current, _configured
    _current = default_paths()
    _configured = False


__all__ = [
    "GamePaths",
    "current",
    "default_paths",
    "is_configured",
    "reset_current",
    "set_current",
]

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
    root = config.base_dir

    # 组件里建了同名目录就用组件那份，否则回退到项目根的同名目录（旧工作区布局）。
    def pick(subdir: str, *parts: str) -> Path:
        if (component_root / subdir).is_dir():
            return component_root.joinpath(subdir, *parts)
        return root.joinpath(subdir, *parts)

    return GamePaths(
        plugin="xiuxian",
        data_dir=pick("data"),
        database_path=pick("database", "game.db"),
        runtime_log_path=pick("database", "runtime_log.db"),
        static_dir=pick("static"),
        templates_root=config.base_dir / "plugins",
    )


_current: GamePaths = default_paths()


def current() -> GamePaths:
    return _current


def static_path(*parts: str) -> Path:
    """读取修仙插件自己的静态资源。"""

    return current().static_dir.joinpath(*parts)


__all__ = [
    "GamePaths",
    "current",
    "default_paths",
    "static_path",
]

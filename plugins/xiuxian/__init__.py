"""xiuxian 组件：自己安装游戏代码，不经过组件契约包。"""

from __future__ import annotations

from pathlib import Path


_ROOT = Path(__file__).resolve().parent
_game_router = None

def setup() -> None:
    global _game_router
    from plugins.xiuxian.game.paths import GamePaths, set_current

    set_current(
        GamePaths(
            plugin="xiuxian",
            data_dir=_ROOT / "data",
            database_path=_ROOT / "database" / "game.db",
            runtime_log_path=_ROOT / "database" / "runtime_log.db",
            static_dir=_ROOT / "static",
            templates_root=_ROOT.parent,
        )
    )

    # 组合根、页面和命令由组件自己安装。
    import plugins.xiuxian.game.app  # noqa: F401
    import plugins.xiuxian.game.cmd  # noqa: F401 - 注册聊天命令
    from plugins.xiuxian.game.web.router import router as game_router
    _game_router = game_router


def web_router():
    return _game_router


def web_pages():
    from plugins.xiuxian.game.pages import contributions

    return contributions()


def web_views():
    from plugins.xiuxian.game.web.battle import detail_view

    return (detail_view(),)


def admin_router():
    return None


static_dir = _ROOT / "static"
legacy_web_paths = True

__all__ = ["admin_router", "setup", "static_dir", "web_pages", "web_router", "web_views"]

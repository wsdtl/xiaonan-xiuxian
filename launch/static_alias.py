"""旧游戏静态路径到组件静态目录的兼容别名。

组件模式下，游戏资源归 `/g/<plugin>/static/`，平台只保留 `/static/platform/`。
迁移期旧数据与旧页面仍写 `/static/images/...`、`/static/tool/...` 等，这里在
ASGI 层按显式清单改写路径；不猜测目录，也不碰平台路径。

旧单游戏模式不启用：`main.create_app` 只在组件模式下挂载本中间件，中间件自身
也以 `plugin_mode()` 作为默认开关。
"""

from __future__ import annotations

from launch.plugins import plugin_mode
from starlette.types import ASGIApp, Receive, Scope, Send

COMPONENT_KEY = "xiuxian"

#: 迁移期仍需旧 `/static/<subdir>/...` 入口的游戏静态目录。
#: 平台目录 `platform` 故意不在表内。
GAME_STATIC_DIRS = frozenset(
    {
        "images",
        "tool",
        "battle-report",
        "world-map",
        "character",
    }
)


def rewrite_static_path(path: str, *, plugin: str = COMPONENT_KEY) -> str | None:
    """把旧游戏静态路径改到组件命名空间；平台路径返回 None。"""

    prefix = "/static/"
    if not path.startswith(prefix):
        return None
    relative = path[len(prefix):]
    head = relative.split("/", 1)[0]
    if head not in GAME_STATIC_DIRS:
        return None
    return f"/g/{plugin}/static/{relative}"


class StaticAliasMiddleware:
    """只改 HTTP 的 `path`/`raw_path`，不碰查询串、请求体与响应。"""

    def __init__(
        self,
        app: ASGIApp,
        *,
        plugin: str = COMPONENT_KEY,
        enabled: bool | None = None,
    ) -> None:
        self.app = app
        self.plugin = plugin
        self.enabled = plugin_mode() if enabled is None else enabled

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.enabled and scope["type"] == "http":
            rewritten = rewrite_static_path(
                str(scope.get("path") or ""), plugin=self.plugin
            )
            if rewritten is not None:
                scope = dict(scope)
                scope["path"] = rewritten
                raw_path = scope.get("raw_path")
                if isinstance(raw_path, bytes):
                    scope["raw_path"] = _rewrite_raw_path(
                        raw_path, plugin=self.plugin
                    )
        await self.app(scope, receive, send)


def _rewrite_raw_path(raw_path: bytes, *, plugin: str) -> bytes:
    """同步 raw_path 前缀；Starlette 路由不读它，但下游日志/代理会读。"""

    old = b"/static/"
    if not raw_path.startswith(old):
        return raw_path
    new = f"/g/{plugin}/static/".encode("ascii")
    return new + raw_path[len(old):]


__all__ = [
    "COMPONENT_KEY",
    "GAME_STATIC_DIRS",
    "StaticAliasMiddleware",
    "rewrite_static_path",
]

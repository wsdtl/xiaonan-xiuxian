"""xiuxian 组件的 HTTP 接口入口：页面声明与数据接口。

页面清单在 `game.pages`，正文与资源在插件根目录的 `web/<页面>/`
（前端）与 `static/`（图片）。本模块补战报详情页，并对外暴露数据接口 router。
都不接触 app，也不依赖插件生命周期。
"""

from __future__ import annotations

from pathlib import Path

from api import PageSpec, PluginWeb

from ..pages import page_spec
from .router import router

_WEB_ROOT = Path(__file__).resolve().parents[2] / "web"


@PluginWeb.view(
    body=(_WEB_ROOT / "battle" / "detail.html").read_text(encoding="utf-8"),
    layout="full",
    stylesheets=("battle/style.css", "battle/enhance.css"),
    module="battle/app.js",
    image_sources=("data:", "https://q.qlogo.cn", "https://*.qlogo.cn"),
)
def _battle_detail() -> PageSpec:
    spec = page_spec("battle")
    return spec.derive(path=f"{spec.path}/{{report_id}}")


__all__ = ["router"]

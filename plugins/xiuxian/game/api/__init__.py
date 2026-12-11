"""修仙组件的页面、资源与数据接口贡献。"""

from dataclasses import replace
from pathlib import Path

from api import EndpointSpec, PageSpec, PluginWeb, WebContribution

from ..pages import page_spec, web_pages
from .data_routes import DATA_ENDPOINTS
from .router import public_scopes

_PLUGIN_ROOT = Path(__file__).resolve().parents[2]
_WEB_ROOT = _PLUGIN_ROOT / "web"


@PluginWeb.view(
    body=(_WEB_ROOT / "battle" / "detail.html").read_text(encoding="utf-8"),
    layout="full",
    stylesheets=("battle/style.css", "battle/enhance.css"),
    module="battle/app.js",
    image_sources=("data:", "https://q.qlogo.cn", "https://*.qlogo.cn"),
)
def _battle_detail() -> PageSpec:
    spec = page_spec("battle")
    return spec.derive(key="battle-detail", path=f"{spec.path}/{{report_id}}")


def web_contribution() -> WebContribution:
    return WebContribution(
        "xiuxian",
        pages=(*web_pages(), replace(_battle_detail, style_scope="battle")),
        endpoints=(*DATA_ENDPOINTS, EndpointSpec("public_scopes", "GET", "/public-scopes", "public_read", public_scopes)),
        web_root=_WEB_ROOT,
        static_root=_PLUGIN_ROOT / "static",
    )


__all__ = ["web_contribution"]

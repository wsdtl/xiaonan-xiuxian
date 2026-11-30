"""修仙插件的公开 HTTP 路由装配。"""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .assembly import router as assembly_router
from .baike import router as baike_router
from .battle import router as battle_router
from .butian import router as butian_router
from .jiaoyi import router as jiaoyi_router
from .lianzhen import router as lianzhen_router
from .lingbao import router as lingbao_router
from .lingtian import router as lingtian_router
from .tongquetai import router as tongquetai_router
from .wanzhen import router as wanzhen_router
from .world_map import router as world_map_router
from .pages import page_path
from .responses import plugin_page, tool_page

router = APIRouter()
router.include_router(assembly_router)
router.include_router(baike_router)
router.include_router(battle_router)
router.include_router(butian_router)
router.include_router(jiaoyi_router)
router.include_router(lianzhen_router)
router.include_router(lingbao_router)
router.include_router(lingtian_router)
router.include_router(tongquetai_router)
router.include_router(wanzhen_router)
router.include_router(world_map_router)


@router.get(page_path("visibility"), response_class=HTMLResponse, include_in_schema=False)
def visibility_page(request: Request) -> HTMLResponse:
    return plugin_page(request, "visibility", "visibility", layout="page")


@router.get(page_path("info"), response_class=HTMLResponse, include_in_schema=False)
def info_page(request: Request) -> HTMLResponse:
    return tool_page(request, "info", "info", stylesheet=True, layout="full")


@router.get(page_path("battle"), response_class=HTMLResponse, include_in_schema=False)
def battle_index(request: Request) -> HTMLResponse:
    return plugin_page(request, "battle", "battle_index", layout="page", module="battle-report/index-form.js")


_STATIC_INGRESS = {
    "/static/page/battle.html": "battle",
    "/static/page/visibility.html": "visibility",
    "/static/battle-report/index.html": "battle",
    "/static/tool/baike/index.html": "baike",
    "/static/tool/butian/index.html": "butian",
    "/static/tool/info/index.html": "info",
    "/static/tool/info/index.html": "info",
    "/static/tool/jiaoyi/index.html": "jiaoyi",
    "/static/tool/lianzhen/index.html": "lianzhen",
    "/static/tool/lingbao/index.html": "lingbao",
    "/static/tool/lingtian/index.html": "lingtian",
    "/static/tool/tongquetai/index.html": "tongquetai",
    "/static/tool/wanzhen/index.html": "wanzhen",
    "/static/tool/zhuangpei/index.html": "assembly",
    "/static/world-map/index.html": "world_map",
}


def legacy_static_entry(request: Request) -> RedirectResponse:
    _, _, asset = request.url.path.partition("/static/")
    target = page_path(_STATIC_INGRESS[f"/static/{asset}"])
    if request.url.query:
        target += f"?{request.url.query}"
    return RedirectResponse(target)


for old_path in _STATIC_INGRESS:
    router.add_api_route(old_path, legacy_static_entry, methods=["GET", "HEAD"], include_in_schema=False)


__all__ = ["router"]

"""修仙插件公开入口的页面正文。"""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from plugins.xiuxian.game.cmd import router as legacy_router
from plugins.xiuxian.game.paths import static_path

from .assembly import router as assembly_router
from .jiaoyi import router as jiaoyi_router
from .pages import page_path

router = APIRouter()
router.include_router(legacy_router)
router.include_router(assembly_router)
router.include_router(jiaoyi_router)


def _page(name: str) -> HTMLResponse:
    return HTMLResponse(static_path("page", name).read_text(encoding="utf-8"))


@router.get(page_path("visibility"), response_class=HTMLResponse, include_in_schema=False)
def visibility_page() -> HTMLResponse:
    """公开的网页资源开关说明。"""

    return _page("visibility.html")


@router.get(page_path("battle"), response_class=HTMLResponse, include_in_schema=False)
def battle_index() -> HTMLResponse:
    """公开战报编号入口。"""

    return _page("battle.html")


def _tool_redirect(request: Request, key: str) -> RedirectResponse:
    target = page_path(key)
    if request.url.query:
        target += f"?{request.url.query}"
    return RedirectResponse(target)


@router.api_route("/static/tool/jiaoyi/index.html", methods=["GET", "HEAD"], include_in_schema=False)
def legacy_jiaoyi_index(request: Request) -> RedirectResponse:
    return _tool_redirect(request, "jiaoyi")


@router.api_route("/static/tool/zhuangpei/index.html", methods=["GET", "HEAD"], include_in_schema=False)
def legacy_assembly_index(request: Request) -> RedirectResponse:
    return _tool_redirect(request, "assembly")


__all__ = ["router"]

"""修仙插件公开入口的页面正文。"""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from plugins.xiuxian.game.paths import static_path

from .pages import page_path

router = APIRouter()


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


__all__ = ["router"]

"""战报页面与它的数据接口。

页面按「分享地址」设计（见 `static/说明.md`）：页面住在 `/battle/<战报编号>`，数据从
同前缀的 `/battle/<编号>/data` 取——**页面一条、数据一条**，用 `view` 参数说明要哪一份：

    /battle/<编号>                     页面（HTML）
    /battle/<编号>/data?view=animation 整场：单位、阵法、环境、事件

文本与动画共用这一份 JSON；页面不再按片段/行动逐个取数。

编号统一使用当前战报库的 report_id，不转换分享链接中的旧编号。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse

from game.app import current_game_services
from launch.paths import static_path

from ...site import PAGE_HEADERS

#: 战报页要把图片画在 <canvas> 或内联 data: 图片上，所以在本页单独声明内容安全策略。
PAGE_CSP = (
    "default-src 'self'; img-src 'self' data: https://q.qlogo.cn https://*.qlogo.cn; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)


def _page_headers() -> dict[str, str]:
    """这一页的响应头：共用基础头 + 本页策略与来源限制。

    头名显式写在本页——下发 HTML 的模块自己声明内容安全策略。
    """

    return {
        **PAGE_HEADERS,
        "Content-Security-Policy": PAGE_CSP,
        "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "SAMEORIGIN",
    }

router = APIRouter(prefix="/battle")
INDEX_HTML = static_path("battle-report", "index.html")

# 战报编号只占一段路径；数据与页面分别使用当前编号。
@router.get("/{report_id}/data", response_class=JSONResponse)
async def battle_report_data(
    report_id: str,
    view: str = Query("animation"),
) -> JSONResponse:
    try:
        payload = await current_game_services().features.zhanbao.view(
            report_id, part=view
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload is None:
        raise HTTPException(status_code=404, detail="没有这一份画面（战报不存在或还没打完）")
    return JSONResponse(payload, headers=PAGE_HEADERS)


@router.get("/{report_id}", response_class=HTMLResponse, include_in_schema=False)
async def battle_report_page() -> HTMLResponse:
    return HTMLResponse(INDEX_HTML.read_text(encoding="utf-8"), headers=_page_headers())


__all__ = ["router"]

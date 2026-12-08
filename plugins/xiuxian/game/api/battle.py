"""战报页面与它的数据接口。

页面按「分享地址」设计（见 `static/说明.md`）：页面住在 `/battle/<战报编号>`，数据从
同前缀的 `/battle/<编号>/data` 取——**页面一条、数据一条**，用 `view` 参数说明要哪一份：

    /battle/<编号>                     页面（HTML）
    /battle/<编号>/data?view=animation 整场：单位、阵法、环境、事件

文本与动画共用这一份 JSON；页面不再按片段/行动逐个取数。

编号统一使用当前战报库的 report_id，不转换分享链接中的旧编号。
"""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from launch import logger
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.zhanbao import BattleReportViewError

from ..pages import page_path
from .responses import ok, page_text


_TEXT = page_text("战报失败", ("内容损坏", "已过期", "画面无效", "无战报"))

router = APIRouter(prefix=page_path("battle"))


# 战报编号只占一段路径；数据与页面分别使用当前编号。
@router.get("/{report_id}/data", response_class=JSONResponse)
async def battle_report_data(
    report_id: str,
    view: str = Query("animation"),
) -> JSONResponse:
    text = _TEXT
    feature = current_game_services().features.zhanbao
    try:
        payload = await feature.view(report_id, part=view)
    except BattleReportViewError as exc:
        if exc.reason == "内容损坏":
            logger.exception("战报内容无法读取: {}", report_id)
        reason = exc.reason if exc.reason in {"内容损坏", "已过期"} else "画面无效"
        detail = text(reason)
        return ok({"detail": detail}, status_code=400)
    if payload is None:
        return ok({"detail": text("无战报")}, status_code=404)
    return ok(payload)


__all__ = ["router"]

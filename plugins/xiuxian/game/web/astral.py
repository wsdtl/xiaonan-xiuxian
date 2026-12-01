"""公开只读的观星/航道页面与数据接口。

航道只由核心按 UTC 时间计算；页面只把当前航段、效果与六段时间线编码成 JSON。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from plugins.xiuxian.game.app import current_game_services
from .pages import page_path
from .responses import PAGE_HEADERS, plugin_page


router = APIRouter(prefix=page_path("astral"))


@router.get("", response_class=HTMLResponse, include_in_schema=False)
def astral_page(request: Request) -> HTMLResponse:
    return plugin_page(
        request,
        "astral",
        "astral",
        layout="full",
        stylesheets=("astral/style.css",),
        module="astral/app.js",
    )


@router.get("/data", response_class=JSONResponse)
async def astral_data() -> JSONResponse:
    now = datetime.now(timezone.utc)
    feature = current_game_services().features.ditu
    state = feature.astral(now)
    phases = feature.astral_phases()
    durations = [phase.duration_seconds for phase in phases]
    total = sum(durations)
    index = next(
        (position for position, phase in enumerate(phases)
         if phase.phase_id == state.phase.phase_id),
        0,
    )
    phase_start = state.started_at
    phase_elapsed = max(0.0, (now - phase_start).total_seconds())
    phase_progress = min(1.0, phase_elapsed / max(1, state.phase.duration_seconds))
    cycle_start = phase_start - timedelta(seconds=sum(durations[:index]))
    cycle_elapsed = max(0.0, (now - cycle_start).total_seconds())
    cycle_progress = min(1.0, cycle_elapsed / max(1, total))
    rows = []
    offset = 0
    for position, phase in enumerate(phases):
        rows.append({
            **_phase(phase),
            "index": position,
            "start_offset": offset,
            "end_offset": offset + phase.duration_seconds,
            "current": position == index,
        })
        offset += phase.duration_seconds
    body = {
        "server_now": _iso(now),
        "cycle_index": state.cycle_index,
        "cycle_seconds": total,
        "cycle_started_at": _iso(cycle_start),
        "cycle_ends_at": _iso(cycle_start + timedelta(seconds=total)),
        "cycle_progress": cycle_progress,
        "phase": _phase(state.phase),
        "phase_index": index,
        "phase_started_at": _iso(state.started_at),
        "phase_ends_at": _iso(state.ends_at),
        "phase_progress": phase_progress,
        "remaining_seconds": max(0, int((state.ends_at - now).total_seconds())),
        "next_phase": _phase(state.next_phase),
        "phases": rows,
    }
    return JSONResponse(body, headers=PAGE_HEADERS)


def _phase(phase) -> dict[str, object]:
    return {
        "id": phase.phase_id,
        "name": phase.name,
        "description": phase.description,
        "duration_seconds": phase.duration_seconds,
        "effects": {str(key): float(value) for key, value in phase.effects.items()},
    }


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


__all__ = ["router"]

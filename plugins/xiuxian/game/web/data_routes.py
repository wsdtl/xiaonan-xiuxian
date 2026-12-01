"""修仙页面数据接口的单一清单；页面本身由 contributions 声明。"""

from __future__ import annotations

from fastapi import APIRouter

from .assembly import router as assembly_router
from .astral import router as astral_router
from .baike import router as baike_router
from .battle import router as battle_router
from .butian import router as butian_router
from .jiaoyi import router as jiaoyi_router
from .lianzhen import router as lianzhen_router
from .lingbao import router as lingbao_router
from .tongquetai import router as tongquetai_router
from .wanzhen import router as wanzhen_router
from .world_map import router as world_map_router

DATA_ROUTERS: tuple[APIRouter, ...] = (
    assembly_router,
    astral_router,
    baike_router,
    battle_router,
    butian_router,
    jiaoyi_router,
    lianzhen_router,
    lingbao_router,
    tongquetai_router,
    wanzhen_router,
    world_map_router,
)

__all__ = ["DATA_ROUTERS"]

"""修仙公开接口声明，处理函数保留在各页面数据模块。"""

from api import EndpointSpec

from ..pages import page_path
from .assembly import assembly_content, assembly_data, assembly_scheme
from .astral import astral_data
from .baike import baike_data
from .battle import battle_report_data
from .butian import butian_data
from .jiaoyi import jiaoyi_data
from .lianzhen import lianzhen_data, lianzhen_preview
from .lingbao import lingbao_data
from .tongquetai import tongquetai_data
from .wanzhen import wanzhen_data
from .world_map import world_map_data


def _read(page, suffix, handler):
    return EndpointSpec(handler.__name__, "GET", f"{page_path(page)}/{suffix}", "public_read", handler)


DATA_ENDPOINTS = (
    _read("assembly", "data", assembly_data),
    _read("assembly", "content", assembly_content),
    EndpointSpec("assembly_scheme", "POST", f"{page_path('assembly')}/scheme", "public_compute", assembly_scheme),
    _read("astral", "data", astral_data),
    _read("baike", "data", baike_data),
    _read("battle", "{report_id}/data", battle_report_data),
    _read("butian", "data", butian_data),
    _read("jiaoyi", "data", jiaoyi_data),
    _read("lianzhen", "data", lianzhen_data),
    _read("lianzhen", "preview", lianzhen_preview),
    _read("lingbao", "data", lingbao_data),
    _read("tongquetai", "data", tongquetai_data),
    _read("wanzhen", "data", wanzhen_data),
    _read("world_map", "data", world_map_data),
)

__all__ = ["DATA_ENDPOINTS"]

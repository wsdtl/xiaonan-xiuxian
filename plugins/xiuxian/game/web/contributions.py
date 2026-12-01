"""xiuxian 页面贡献清单：插件只声明一次，框架自动挂载页面路由。"""

from __future__ import annotations

from api import PageContribution, PageSpec, register_page

#: 页面身份与菜单归属的单一来源；数据路由仍由各页模块自己的 router 提供。
_SPECS = (
    PageSpec("baike", "百科", "/baike", plugin="xiuxian", menu_group="资料"),
    PageSpec("astral", "观星", "/astral", plugin="xiuxian", menu_group="资料"),
    PageSpec("world_map", "世界地图", "/world-map", plugin="xiuxian", menu_group="资料"),
    PageSpec("battle", "战报", "/battle", plugin="xiuxian", menu_group="资料"),
    PageSpec("info", "玩法说明", "/info", plugin="xiuxian", menu_group="资料"),
    PageSpec("assembly", "装配台", "/assembly", plugin="xiuxian", menu_group="修行"),
    PageSpec("lingbao", "灵宝", "/lingbao", plugin="xiuxian", menu_group="修行"),
    PageSpec("wanzhen", "万珍殿", "/wanzhen", plugin="xiuxian", menu_group="宗门"),
    PageSpec("lianzhen", "演阵台", "/lianzhen", plugin="xiuxian", menu_group="宗门"),
    PageSpec("butian", "补天", "/butian", plugin="xiuxian", menu_group="特殊地点"),
    PageSpec("tongquetai", "铜雀台", "/tongquetai", plugin="xiuxian", menu_group="特殊地点"),
    PageSpec("jiaoyi", "交易", "/jiaoyi", plugin="xiuxian", menu_group="坊市"),
)


def register_specs() -> None:
    """包导入时登记一次页面身份，让各页 router 能在导入时读取 path。"""

    for spec in _SPECS:
        if register_page(spec) is not spec:
            raise RuntimeError(f"页面注册冲突：{spec.key}")


def contributions() -> tuple[PageContribution, ...]:
    """返回页面处理器清单；框架只消费这份清单，不猜插件目录。"""

    from . import astral, assembly, baike, butian, jiaoyi, lianzhen, lingbao
    from . import tongquetai, wanzhen, world_map
    from .router import battle_index, info_page

    handlers = {
        "baike": baike.baike_page,
        "astral": astral.astral_page,
        "world_map": world_map.world_map_page,
        "battle": battle_index,
        "info": info_page,
        "assembly": assembly.assembly_page,
        "lingbao": lingbao.lingbao_page,
        "wanzhen": wanzhen.wanzhen_page,
        "lianzhen": lianzhen.lianzhen_page,
        "butian": butian.butian_page,
        "tongquetai": tongquetai.tongquetai_page,
        "jiaoyi": jiaoyi.jiaoyi_page,
    }
    return tuple(PageContribution(spec, handlers[spec.key]) for spec in _SPECS)


__all__ = ["contributions", "register_specs"]

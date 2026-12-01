"""xiuxian 页面贡献清单：页面、正文、版式与资源只声明一次。"""

from __future__ import annotations

from pathlib import Path

from api import PageContribution, PageSpec, register_page

#: (页面身份, 正文模板, 版式, 同源样式, 页面模块)
_PAGES = (
    (
        PageSpec("baike", "百科", "/baike", plugin="xiuxian", menu_group="资料"),
        "baike", "wide", ("tool/baike/style.css",), "tool/baike/app.js",
    ),
    (
        PageSpec("astral", "观星", "/astral", plugin="xiuxian", menu_group="资料"),
        "astral", "full", ("astral/style.css",), "astral/app.js",
    ),
    (
        PageSpec("world_map", "世界地图", "/world-map", plugin="xiuxian", menu_group="资料"),
        "world_map", "full", ("world-map/style.css",), "world-map/app.js",
    ),
    (
        PageSpec("battle", "战报", "/battle", plugin="xiuxian", menu_group="资料"),
        "battle_index", "page", (), "battle-report/index-form.js",
    ),
    (
        PageSpec("info", "玩法说明", "/info", plugin="xiuxian", menu_group="资料"),
        "info", "full", ("tool/info/style.css",), "tool/info/app.js",
    ),
    (
        PageSpec("assembly", "装配台", "/assembly", plugin="xiuxian", menu_group="修行"),
        "assembly", "wide", ("tool/zhuangpei/style.css",), "tool/zhuangpei/app.js",
    ),
    (
        PageSpec("lingbao", "灵宝", "/lingbao", plugin="xiuxian", menu_group="修行"),
        "lingbao", "page", (), "tool/lingbao/app.js",
    ),
    (
        PageSpec("wanzhen", "万珍殿", "/wanzhen", plugin="xiuxian", menu_group="宗门"),
        "wanzhen", "page", (), "tool/wanzhen/app.js",
    ),
    (
        PageSpec("lianzhen", "演阵台", "/lianzhen", plugin="xiuxian", menu_group="宗门"),
        "lianzhen", "page", (), "tool/lianzhen/app.js",
    ),
    (
        PageSpec("butian", "补天", "/butian", plugin="xiuxian", menu_group="特殊地点"),
        "butian", "page", (), "tool/butian/app.js",
    ),
    (
        PageSpec("tongquetai", "铜雀台", "/tongquetai", plugin="xiuxian", menu_group="特殊地点"),
        "tongquetai", "page", (), "tool/tongquetai/app.js",
    ),
    (
        PageSpec("jiaoyi", "交易", "/jiaoyi", plugin="xiuxian", menu_group="坊市"),
        "jiaoyi", "page", (), "tool/jiaoyi/app.js",
    ),
)

_SPECS = tuple(item[0] for item in _PAGES)


def register_specs() -> None:
    """包导入时登记一次页面身份，让各页 router 能在导入时读取 path。"""

    for spec in _SPECS:
        if register_page(spec) is not spec:
            raise RuntimeError(f"页面注册冲突：{spec.key}")


def _body(template: str) -> str:
    return Path(__file__).with_name(f"{template}.html").read_text(encoding="utf-8")


def contributions() -> tuple[PageContribution, ...]:
    """返回完整页面清单；框架只消费这份清单，不猜插件目录。"""

    return tuple(
        PageContribution(
            spec,
            body=_body(template),
            layout=layout,
            stylesheets=stylesheets,
            module=module,
        )
        for spec, template, layout, stylesheets, module in _PAGES
    )


__all__ = ["contributions", "register_specs"]

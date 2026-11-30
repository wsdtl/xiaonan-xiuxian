"""从正式展示数据读取导航标签。"""

from collections.abc import Mapping


def _navigation_data() -> Mapping[str, object]:
    from .app import current_game_services

    data = current_game_services().core.data.dataset("导航规则").get("导航")
    if not isinstance(data, Mapping):
        raise RuntimeError("基础/定义/导航.json 缺少导航数据")
    return data


def page_button_label(*, previous: bool) -> str:
    """读取分页按钮的展示标签。"""

    pages = _navigation_data().get("分页")
    if not isinstance(pages, Mapping):
        raise RuntimeError("基础/定义/导航.json 缺分页数据")
    key = "上一页" if previous else "下一页"
    return str(pages[key])


def navigation_button_label(key: str) -> str:
    """各组件共用的导航标签。"""

    labels = _navigation_data().get("导航")
    if not isinstance(labels, Mapping):
        raise RuntimeError("基础/定义/导航.json 缺导航标签")
    return str(labels[key])

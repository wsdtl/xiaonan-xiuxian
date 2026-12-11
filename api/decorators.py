"""插件页面声明构造器；装饰器只返回本地声明，不修改全局状态。"""

from collections.abc import Callable, Sequence

from .page_contrib import PageContribution, PageView
from .pages import PageSpec


def _declared(kind, body, layout, stylesheets, module, image_sources):
    if isinstance(stylesheets, str):
        raise TypeError("stylesheets 必须是路径序列，单项请写成 (路径,)")

    def decorate(builder: Callable[[], PageSpec]) -> PageContribution:
        return kind(builder(), body, layout, tuple(stylesheets), module, tuple(image_sources))

    return decorate


class PluginWeb:
    """构造页面记录，由组件的 web_contribution 显式返回。"""

    @staticmethod
    def page(*, body: str, layout: str = "page", stylesheets: Sequence[str] = (),
             module: str = "", image_sources: Sequence[str] = ()) -> Callable:
        return _declared(PageContribution, body, layout, stylesheets, module, image_sources)

    @staticmethod
    def view(*, body: str, layout: str = "page", stylesheets: Sequence[str] = (),
             module: str = "", image_sources: Sequence[str] = ()) -> Callable:
        return _declared(PageView, body, layout, stylesheets, module, image_sources)


__all__ = ["PluginWeb"]

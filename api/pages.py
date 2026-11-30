"""页面注册表。

页面只描述“入口”，不实现业务页面：key 稳定、title 展示、path 是站内地址，
access 决定它进公开菜单还是主人后台。公开页与后台页都由同一张注册表生成，
调用方不需要碰菜单模板。

边界：本模块只依赖标准库；注册表是进程内单例，启动时由 api 包导入一次。
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Literal

Access = Literal["public", "owner"]


@dataclass(frozen=True)
class PageSpec:
    """一个页面入口的稳定描述。

    参数顺序按冻结口径：key, title, path, access, audience, menu_group, menu_label。
    access 只允许 public / owner；owner 页面不会出现在公开菜单里。
    """

    key: str
    title: str
    path: str
    access: Access = "public"
    audience: str = "所有访客"
    menu_group: str = "门户"
    menu_label: str = ""
    #: 页面归属：platform 或游戏组件 key；平台不因注册而托管组件页面。
    plugin: str = "platform"
    #: 页面处理器显式装配平台壳时，跳过旧文档包装。
    explicit_shell: bool = False

    def __post_init__(self) -> None:
        key = str(self.key or "").strip()
        title = str(self.title or "").strip()
        path = str(self.path or "").strip()
        access = str(self.access or "").strip()
        audience = str(self.audience or "").strip() or "所有访客"
        menu_group = str(self.menu_group or "").strip() or "门户"
        menu_label = str(self.menu_label or "").strip() or title
        plugin = str(self.plugin or "").strip().lower()

        if not plugin or any(ch.isspace() for ch in plugin) or "/" in plugin:
            raise ValueError("PageSpec.plugin 必须是非空且不含空白/斜杠的稳定标识")
        if not key or any(ch.isspace() for ch in key) or "/" in key:
            raise ValueError("PageSpec.key 必须是非空且不含空白/斜杠的稳定标识")
        if not title:
            raise ValueError("PageSpec.title 不能为空")
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("PageSpec.path 必须是以 / 开头的站内路径")
        if any(ch.isspace() for ch in path) or any(ch in path for ch in ('"', "'", "<", ">")):
            raise ValueError("PageSpec.path 不能包含空白、引号或尖括号")
        if access not in {"public", "owner"}:
            raise ValueError("PageSpec.access 只能是 public 或 owner")

        object.__setattr__(self, "key", key)
        object.__setattr__(self, "title", title)
        object.__setattr__(self, "path", path)
        object.__setattr__(self, "access", access)
        object.__setattr__(self, "audience", audience)
        object.__setattr__(self, "menu_group", menu_group)
        object.__setattr__(self, "menu_label", menu_label)
        object.__setattr__(self, "plugin", plugin)

    @property
    def label(self) -> str:
        """菜单里显示的短标签。"""

        return self.menu_label or self.title


class PageRegistry:
    """页面注册表：key 与 path 都唯一。

    重复注册直接报错而不是覆盖：页面入口是跨组件契约，静默覆盖会让菜单
    指向错误的实现。需要换页面时先删旧注册（当前不做热卸载）。
    """

    def __init__(self) -> None:
        self._pages: OrderedDict[str, PageSpec] = OrderedDict()
        self._paths: dict[str, str] = {}

    def register(self, spec: PageSpec) -> PageSpec:
        if not isinstance(spec, PageSpec):
            raise TypeError("register_page 只接受 PageSpec")
        if spec.key in self._pages:
            raise ValueError(f"页面 key 已注册：{spec.key}")
        if spec.path in self._paths:
            raise ValueError(f"页面路径已注册：{spec.path} -> {self._paths[spec.path]}")
        self._pages[spec.key] = spec
        self._paths[spec.path] = spec.key
        return spec

    def all(self) -> tuple[PageSpec, ...]:
        return tuple(self._pages.values())

    def get(self, key: str) -> PageSpec | None:
        return self._pages.get(str(key or "").strip())

    def by_access(self, access: Access) -> tuple[PageSpec, ...]:
        return tuple(page for page in self._pages.values() if page.access == access)

    def by_component(
        self, plugin: str, access: Access | None = None
    ) -> tuple[PageSpec, ...]:
        value = str(plugin or "").strip().lower()
        return tuple(
            page
            for page in self._pages.values()
            if page.plugin == value and (access is None or page.access == access)
        )

    def grouped(
        self, access: Access, plugin: str | None = None
    ) -> tuple[tuple[str, tuple[PageSpec, ...]], ...]:
        """按注册顺序把同一 access 的页面分组；组内顺序也保持注册顺序。"""

        groups: OrderedDict[str, list[PageSpec]] = OrderedDict()
        for page in self.by_access(access):
            if plugin is not None and page.plugin != plugin:
                continue
            groups.setdefault(page.menu_group, []).append(page)
        return tuple((name, tuple(items)) for name, items in groups.items())

    def remove_component(self, plugin: str) -> None:
        """移除某组件注册的页面；组件启动失败时回滚用。"""

        value = str(plugin or "").strip().lower()
        for key, page in tuple(self._pages.items()):
            if page.plugin != value:
                continue
            self._pages.pop(key, None)
            self._paths.pop(page.path, None)

    def clear(self) -> None:
        """仅测试或重新装配时使用；正式进程只在启动时注册一次。"""

        self._pages.clear()
        self._paths.clear()


registry = PageRegistry()


def register_page(spec: PageSpec) -> PageSpec:
    """注册一个页面入口；重复 key 或重复 path 都会抛 ValueError。"""

    return registry.register(spec)


def unregister_component(plugin: str) -> None:
    registry.remove_component(plugin)


def page_specs() -> tuple[PageSpec, ...]:
    return registry.all()


def public_pages() -> tuple[PageSpec, ...]:
    return registry.by_access("public")


def owner_pages() -> tuple[PageSpec, ...]:
    return registry.by_access("owner")


def grouped_pages(
    access: Access, plugin: str | None = None
) -> tuple[tuple[str, tuple[PageSpec, ...]], ...]:
    return registry.grouped(access, plugin)


#: 平台自己的页面入口；游戏页面由组件注册，不在这里。
BUILTIN_PAGES: tuple[PageSpec, ...] = (
    PageSpec("home", "首页", "/", access="public", audience="所有访客", menu_group="门户", menu_label="首页"),
    PageSpec("console", "平台聊天台", "/admin/console", access="owner", audience="主人", menu_group="后台", menu_label="平台聊天台"),
    PageSpec("identity", "身份管理", "/admin/identity", access="owner", audience="主人", menu_group="后台", menu_label="身份管理"),
)


def _install_builtin_pages() -> None:
    for page in BUILTIN_PAGES:
        registry.register(page)


_install_builtin_pages()


__all__ = [
    "Access",
    "BUILTIN_PAGES",
    "PageRegistry",
    "PageSpec",
    "grouped_pages",
    "owner_pages",
    "page_specs",
    "public_pages",
    "register_page",
    "registry",
    "unregister_component",
]

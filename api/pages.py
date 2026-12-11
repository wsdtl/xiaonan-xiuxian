"""页面注册表。

页面只描述“入口”，不实现业务页面：key 稳定、title 展示、path 是站内地址，
surface 决定公开或后台外壳，access 必须与之匹配。两个域从同一应用注册表
分别生成菜单，调用方只声明页面。

边界：本模块只依赖标准库。每个应用在装配时创建并封存自己的注册表。
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, replace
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
    show_on_home: bool = True
    show_in_nav: bool = True
    order: int = 0
    summary: str = ""
    surface: Literal["public", "admin"] = "public"
    parent: str = ""
    active_menu: str = ""
    show_in_menu: bool = True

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

    def derive(self, **changes: object) -> PageSpec:
        """按现有身份派生一个新页面，只覆盖显式给出的字段。

        用于详情页这类「同属一个页面族、只换路径」的场景：

            spec.derive(path=f"{spec.path}/{{report_id}}")
        """

        return replace(self, **changes)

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
        self._sealed = False

    def seal(self) -> None:
        self._sealed = True

    def _check_open(self) -> None:
        if self._sealed:
            raise RuntimeError("页面注册表已封存")

    def register(self, spec: PageSpec) -> PageSpec:
        self._check_open()
        if not isinstance(spec, PageSpec):
            raise TypeError("register_page 只接受 PageSpec")
        if (spec.surface, spec.access) not in {("public", "public"), ("admin", "owner")}:
            raise ValueError(f"{spec.plugin}:{spec.key} 页面域与权限不匹配：{spec.path}")
        if spec.surface == "public" and (spec.parent or spec.active_menu):
            raise ValueError(f"{spec.plugin}:{spec.key} 公开页不能声明后台父级或高亮：{spec.path}")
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
        self, access: Access, plugin: str | None = None, *, home: bool = False,
    ) -> tuple[tuple[str, tuple[PageSpec, ...]], ...]:
        """按注册顺序把同一 access 的页面分组；组内顺序也保持注册顺序。"""

        groups: OrderedDict[str, list[PageSpec]] = OrderedDict()
        for page in sorted(self.by_access(access), key=lambda item: item.order):
            if not (page.show_on_home if home else page.show_in_nav):
                continue
            if plugin is not None and page.plugin != plugin:
                continue
            groups.setdefault(page.menu_group, []).append(page)
        return tuple((name, tuple(items)) for name, items in groups.items())

    def admin_children(self, parent: str = "") -> tuple[PageSpec, ...]:
        return tuple(sorted(
            (page for page in self.all() if page.surface == "admin" and page.show_in_menu and page.parent == parent),
            key=lambda page: page.order,
        ))

    def validate_admin_tree(self) -> None:
        for page in self.all():
            if page.surface != "admin":
                continue
            seen = {page.key}
            parent = page.parent
            while parent:
                target = self.get(parent)
                if target is None or target.surface != "admin" or not target.show_in_menu or parent in seen:
                    raise ValueError(f"{page.plugin}:{page.key} 后台父级无效或循环：{page.path} → {parent}")
                seen.add(parent)
                parent = target.parent
            if page.active_menu:
                target = self.get(page.active_menu)
                if target is None or target.surface != "admin" or not target.show_in_menu:
                    raise ValueError(f"{page.plugin}:{page.key} 后台高亮引用无效：{page.path} → {page.active_menu}")

    def remove_component(self, plugin: str) -> None:
        """移除某组件注册的页面；组件启动失败时回滚用。"""

        self._check_open()
        value = str(plugin or "").strip().lower()
        for key, page in tuple(self._pages.items()):
            if page.plugin != value:
                continue
            self._pages.pop(key, None)
            self._paths.pop(page.path, None)

    def clear(self) -> None:
        """仅测试或重新装配时使用；正式进程只在启动时注册一次。"""

        self._check_open()
        self._pages.clear()
        self._paths.clear()


#: 平台自己的页面入口；游戏页面由组件注册，不在这里.
BUILTIN_PAGES: tuple[PageSpec, ...] = (
    PageSpec("home", "首页", "/", access="public", audience="所有访客", menu_group="门户", menu_label="首页"),
)


__all__ = [
    "Access",
    "BUILTIN_PAGES",
    "PageRegistry",
    "PageSpec",
]

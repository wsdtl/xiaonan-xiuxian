"""平台页面框架：所有 HTML 页面（门户、登录、后台、插件页面）共用同一副文档骨架。

不引模板引擎；所有动态值先 html.escape，静态资源走 launch.paths.static_url。
导航从 api.pages 注册表生成：公开页面对所有人可见，主人页面只在有会话时出现。
安全响应头只在这里定义一份，插件页面通过 page_headers() 取用。
"""

from __future__ import annotations

import html
import json
from collections.abc import Sequence
from typing import Literal

from launch.config import config
from launch.paths import static_url

from .auth import PlatformSession
from .pages import PageRegistry, PageSpec

Layout = Literal["page", "wide", "full", "bare"]

THEME_CSS = static_url("platform", "theme.css")
UI_CSS = static_url("platform", "ui.css")
SHELL_CSS = static_url("platform", "shell.css")
THEME_JS = static_url("platform", "theme.js")
SHELL_JS = static_url("platform", "shell.js")
PAGE_JS = static_url("platform", "page.js")


def _csp(image_sources: Sequence[str] = ()) -> str:
    images = " ".join(("'self'", "data:", *image_sources))
    return "; ".join((
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        f"img-src {images}",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ))


def page_headers(image_sources: Sequence[str] = ()) -> dict[str, str]:
    """HTML 页面统一响应头；image_sources 只追加允许的外部图片来源。"""

    return {
        "Cache-Control": "no-store",
        "Content-Security-Policy": _csp(image_sources),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
        "X-Frame-Options": "DENY",
    }


CSP = _csp()
PAGE_HEADERS = page_headers()

#: JSON 响应统一头；与 HTML 页面头并列，放在同一处，避免各路由手写。
JSON_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}

_ICONS = {
    "dark": '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M20.5 14.6A8.5 8.5 0 0 1 9.4 3.5a.6.6 0 0 0-.8-.7A9.7 9.7 0 1 0 21.2 15.4a.6.6 0 0 0-.7-.8Z"/></svg>',
    "light": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.6" fill="currentColor"/><g stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M12 2.5v2.2M12 19.3v2.2M2.5 12h2.2M19.3 12h2.2M5.3 5.3l1.6 1.6M17.1 17.1l1.6 1.6M5.3 18.7l1.6-1.6M17.1 6.9l1.6-1.6"/></g></svg>',
    "system": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.6" fill="none" stroke="currentColor" stroke-width="1.8"/><path fill="currentColor" d="M12 3.4a8.6 8.6 0 0 1 0 17.2Z"/></svg>',
}
_THEME_LABELS = (("dark", "丹炉 · 深色"), ("light", "宣纸 · 浅色"), ("system", "跟随系统"))


def _e(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def _brand() -> str:
    return str(config.project.name or "平台")


def _public_nav(registry: PageRegistry, current: str) -> str:
    parts: list[str] = []
    for name, pages in registry.grouped("public"):
        if len(pages) == 1:
            parts.append(_nav_link(pages[0], current, "xn-nav-link"))
            continue
        classes = ["xn-nav-group"]
        if any(page.key == current for page in pages):
            classes.append("is-current")
        links = "".join(_nav_link(page, current) for page in pages)
        parts.append(
            f'<div class="{" ".join(classes)}">'
            f'<button class="xn-nav-trigger" type="button" aria-expanded="false">{_e(name)}</button>'
            f'<span class="xn-nav-group-label">{_e(name)}</span>'
            f'<div class="xn-nav-menu">{links}</div></div>'
        )
    return "".join(parts)


def _nav_link(page: PageSpec, current: str, css_class: str = "") -> str:
    classes = f' class="{css_class}"' if css_class else ""
    here = ' aria-current="page"' if page.key == current else ""
    return f'<a{classes} href="{_e(page.path)}"{here}>{_e(page.label)}</a>'


def _theme_switch() -> str:
    buttons = "".join(
        f'<button type="button" data-theme-choice="{key}" aria-pressed="false" '
        f'aria-label="{label}" title="{label}">{_ICONS[key]}</button>'
        for key, label in _THEME_LABELS
    )
    return f'<div class="xn-theme" role="group" aria-label="主题">{buttons}</div>'


def _admin_session_tools(session: PlatformSession | None) -> str:
    if session is None:
        return ""
    return (
        f'<span class="xn-session-who">主人 · <b>{_e(session.username)}</b></span>'
        '<button class="xn-btn is-small" type="button" data-logout>退出</button>'
    )


def page_title(page: PageSpec) -> str:
    return f"{_brand()} · {page.title}"


def _admin_menu(pages: PageRegistry, active: str, parent: str = "") -> str:
    return "<ul>" + "".join(
        '<li><a data-admin-link data-menu-key="' + _e(page.key) + '" href="' + _e(page.path) + '"'
        + (' aria-current="page"' if page.key == active else '') + '>' + _e(page.label) + '</a>'
        + (_admin_menu(pages, active, page.key) if pages.admin_children(page.key) else '') + '</li>'
        for page in pages.admin_children(parent)
    ) + "</ul>"


def _document(
    *,
    title: str,
    body: str,
    session: PlatformSession | None,
    page_key: str,
    layout: Layout = "page",
    stylesheets: Sequence[str] = (),
    scripts: Sequence[str] = (),
    modules: Sequence[str] = (),
    module: str = "",
    login_page: bool = False,
    pages: PageRegistry | None = None,
    admin: bool = False,
    active_menu: str = "",
    path_params: dict | None = None,
) -> str:
    brand = _brand()
    csrf = (
        f'  <meta name="csrf-token" content="{_e(session.csrf_token)}">\n'
        if admin and session is not None else ""
    )
    links = "".join(
        f'  <link rel="stylesheet" href="{_e(url)}">\n'
        for url in (THEME_CSS, UI_CSS, SHELL_CSS)
    )
    links += "".join(f'  <link rel="stylesheet" data-page-style href="{_e(url)}">\n' for url in stylesheets)
    content = body if layout in {"full", "bare"} else (
        f'<div class="xn-page{" is-wide" if layout == "wide" else ""}">{body}</div>'
    )
    module_attr = f' data-module="{_e(module)}"' if module else ""
    tail = f'  <script src="{_e(SHELL_JS)}" defer></script>\n'
    tail += "".join(f'  <script src="{_e(url)}" defer></script>\n' for url in scripts)
    tail += "".join(f'  <script src="{_e(url)}" type="module"></script>\n' for url in modules)
    if module or admin:
        tail += f'  <script src="{_e(PAGE_JS)}" type="module"></script>\n'
    surface = "admin" if admin else "login" if login_page else "public"
    brand_label = f"{brand} · 主人后台" if admin else brand
    brand_path = "/admin" if admin else "/"
    if admin or login_page:
        menu = '<a class="xn-nav-link" href="/">公开门户</a>'
        nav_label = "返回公开门户"
        tools = _admin_session_tools(session) if admin else ""
    else:
        menu = _public_nav(pages or PageRegistry(), page_key)
        nav_label = "公开导航"
        tools = ('<a class="xn-btn is-small" href="/admin">进入后台</a>' if session else
                 '<a class="xn-btn is-small" href="/login">主人登录</a>')
    if admin:
        content = (f'<div class="xn-admin"><details class="xn-admin-menu" open>'
                   f'<summary>后台菜单</summary><nav aria-label="后台导航">{_admin_menu(pages, active_menu)}</nav></details>'
                   f'<section class="xn-admin-work"><p data-navigation-status role="status" hidden></p>'
                   f'<div data-admin-content>{content}</div></section></div>')
        module_attr += ' data-admin="true" data-path-params="' + _e(json.dumps(path_params or {})) + '"'
    return (
        "<!doctype html>\n"
        '<html lang="zh-CN" data-theme="dark">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        f"  <title>{_e(title)}</title>\n"
        f"{csrf}"
        f'  <script src="{_e(THEME_JS)}"></script>\n'
        f"{links}"
        "</head>\n"
        f'<body class="xn-site" data-surface="{surface}" data-page="{_e(page_key)}">\n'
        '  <a class="xn-skip" href="#main">跳到正文</a>\n'
        '  <header class="xn-header">\n'
        '    <div class="xn-header-inner">\n'
        f'      <a class="xn-brand" href="{brand_path}" aria-label="{_e(brand_label)}"><span class="xn-brand-seal" aria-hidden="true">{_e(brand[:1])}</span>'
        f'<span class="xn-brand-name">{_e(brand_label)}</span></a>\n'
        f'      <nav class="xn-nav" id="xn-nav" aria-label="{nav_label}">{menu}</nav>\n'
        f'      <div class="xn-tools">{_theme_switch()}<div class="xn-session">{tools}</div></div>\n'
        '      <button class="xn-nav-toggle" type="button" aria-expanded="false" aria-controls="xn-nav" aria-label="菜单">'
        '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>\n'
        "    </div>\n"
        "  </header>\n"
        f'  <main id="main" class="xn-main" data-layout="{_e(layout)}"{module_attr} tabindex="-1">\n'
        f"{content}\n"
        "  </main>\n"
        f'  <footer class="xn-footer"><span>{_e(brand)} · 统一入口</span><span>公开页面无需登录；后台仅对主人开放。</span></footer>\n'
        f"{tail}"
        "</body>\n"
        "</html>\n"
    )


def render_page(
    page: PageSpec,
    *,
    body: str,
    session: PlatformSession | None,
    layout: Layout = "page",
    stylesheets: Sequence[str] = (),
    scripts: Sequence[str] = (),
    modules: Sequence[str] = (),
    module: str = "",
    pages: PageRegistry | None = None,
    page_key: str = "",
    active_menu: str = "",
    path_params: dict | None = None,
) -> str:
    """把已注册页面的正文装进平台框架；插件页面与平台页面都走这里。"""

    return _document(
        title=page_title(page),
        admin=page.surface == "admin",
        active_menu=active_menu,
        path_params=path_params,
        body=body,
        session=session,
        page_key=page_key or page.key,
        pages=pages,
        layout=layout,
        stylesheets=stylesheets,
        scripts=scripts,
        modules=modules,
        module=module,
    )


def _public_cards(registry: PageRegistry) -> str:
    blocks: list[str] = []
    for group, pages in registry.grouped("public", home=True):
        cards = "".join(
            f'<a class="xn-card" href="{_e(page.path)}">'
            f'<span class="xn-card-kicker">{_e(group)}</span>'
            f'<span class="xn-card-title">{_e(page.title)}</span>'
            f'<span class="xn-card-meta">{_e(page.summary or page.audience)}</span>'
            "</a>"
            for page in pages
            if page.path != "/"
        )
        if cards:
            blocks.append(
                f'<section class="xn-group"><h2 class="xn-group-title">{_e(group)}</h2>'
                f'<div class="xn-cards">{cards}</div></section>'
            )
    return "".join(blocks) or '<p class="xn-empty">暂无页面</p>'


def render_public_portal(session: PlatformSession | None, pages: PageRegistry) -> str:
    """GET /：门户，只列出公开页面。"""

    brand = _brand()
    featured = (
        ("baike", "查修行资料", "按分类查功法、道具与状态。"),
        ("assembly", "试一套构筑", "挑选候选，生成可在聊天里导入的装配码。"),
        ("battle", "回看一场战斗", "凭聊天里收到的战报编号打开回放。"),
    )
    visible = {page.key: page for _, group in pages.grouped("public", home=True) for page in group}
    shortcuts = "".join(
        f'<a class="xn-card" href="{_e(visible[key].path)}">'
        f'<span class="xn-card-kicker">{_e(visible[key].label)}</span>'
        f'<span class="xn-card-title">{title}</span><span class="xn-card-meta">{summary}</span></a>'
        for key, title, summary in featured if key in visible
    )
    shortcuts = f'<nav class="xn-portal-shortcuts" aria-label="常用入口">{shortcuts}</nav>' if shortcuts else ""
    body = (
        '<section class="xn-hero xn-portal-hero">'
        f'<h1 class="xn-title">{_e(brand)}</h1>'
        '<p class="xn-lede">查修行资料、试一套构筑，或按编号回看战斗。</p>'
        f'</section>{shortcuts}'
        f'<section class="xn-panel xn-portal-directory" id="pages"><h2 class="xn-panel-title">浏览全部公开页面</h2>{_public_cards(pages)}</section>'
    )
    return render_page(PageSpec("home", "首页", "/"), body=body, session=session, pages=pages)


def render_login_page(
    session: PlatformSession | None,
    *,
    next_path: str = "",
    disabled_reason: str = "",
) -> str:
    """GET /login：登录页；未配置时明确展示“登录关闭”。"""

    if session is not None:
        content = (
            '<p class="xn-eyebrow">主人通道</p><h1 class="xn-title">已经登录</h1>'
            f'<p class="xn-lede">当前身份：{_e(session.username)}（{_e(session.internal_id)}）。</p>'
            f'<div class="xn-hero-actions"><a class="xn-btn is-primary" href="{_e(next_path or "/admin")}">进入后台</a></div>'
        )
    elif disabled_reason:
        content = (
            '<p class="xn-eyebrow">主人通道</p><h1 class="xn-title">登录尚未启用</h1>'
            f'<p class="xn-note is-danger">{_e(disabled_reason)}。</p>'
            '<p class="xn-lede">请部署者在 .env 中配置 WEB_CONSOLE_PASSWORD 与 OWNER_INTERNAL_ID 后重启服务。</p>'
            '<div class="xn-hero-actions"><a class="xn-btn" href="/">返回门户</a></div>'
        )
    else:
        content = (
            '<p class="xn-eyebrow">主人通道</p><h1 class="xn-title">登录后台</h1>'
            '<p class="xn-lede">用户名填写主人列表中的 internal_id 或 QQ 号；密码是全体主人共享的网页密码。</p>'
            '<form class="xn-form" data-login-form action="/login" method="post" autocomplete="on">'
            f'<input type="hidden" name="next" value="{_e(next_path)}">'
            '<label class="xn-field is-block"><span class="xn-field-label">用户名</span>'
            '<input class="xn-input" name="username" type="text" autocomplete="username" required autofocus></label>'
            '<label class="xn-field is-block"><span class="xn-field-label">密码</span>'
            '<input class="xn-input" name="password" type="password" autocomplete="current-password" required></label>'
            '<button class="xn-btn is-primary" type="submit">登录</button>'
            '<p class="xn-form-status" data-login-status role="status" aria-live="polite"></p>'
            "</form>"
            '<p class="xn-note">连续失败会触发限速；本页不提供注册、找回密码或配置编辑。</p>'
        )
    return _document(
        title=f"{_brand()} · 主人登录",
        body=f'<div class="xn-center"><section class="xn-panel">{content}</section></div>',
        session=session,
        page_key="login",
        login_page=True,
    )


def admin_body(session: PlatformSession) -> str:
    """GET /admin：后台首页，列出主人页面与当前会话。"""

    body = (
        '<section class="xn-hero is-compact"><p class="xn-eyebrow">主人通道</p>'
        '<h1 class="xn-title">后台首页</h1><p class="xn-lede">从后台菜单进入聊天台或其他已启用的管理页面。</p></section>'
        '<section class="xn-panel"><h2 class="xn-panel-title">当前会话</h2><dl class="xn-dl">'
        f"<dt>登录名</dt><dd>{_e(session.username)}</dd>"
        f"<dt>internal_id</dt><dd>{_e(session.internal_id)}</dd>"
        f"<dt>过期时间</dt><dd>{_e(session.expires_at_iso)}</dd></dl>"
        '<div class="xn-hero-actions"><button class="xn-btn is-danger" type="button" data-logout>退出登录</button></div>'
        "</section>"
    )
    return body


__all__ = [
    "CSP",
    "JSON_HEADERS",
    "PAGE_HEADERS",
    "SHELL_CSS",
    "SHELL_JS",
    "page_headers",
    "admin_body",
    "render_login_page",
    "render_page",
    "render_public_portal",
]

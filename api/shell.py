"""平台页面框架：所有 HTML 页面（门户、登录、后台、插件页面）共用同一副文档骨架。

不引模板引擎；所有动态值先 html.escape，静态资源走 launch.paths.static_url。
导航从 api.pages 注册表生成：公开页面对所有人可见，主人页面只在有会话时出现。
安全响应头只在这里定义一份，插件页面通过 page_headers() 取用。
"""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from typing import Literal

from launch.config import config
from launch.paths import static_url

from .auth import PlatformSession
from .pages import PageSpec, grouped_pages, registry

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


def _nav(session: PlatformSession | None, current: str) -> str:
    groups = [(name, pages, False) for name, pages in grouped_pages("public")]
    if session is not None:
        groups += [(name, pages, True) for name, pages in grouped_pages("owner")]
    parts: list[str] = []
    for name, pages, owner in groups:
        if len(pages) == 1 and not owner:
            parts.append(_nav_link(pages[0], current, "xn-nav-link"))
            continue
        classes = ["xn-nav-group"]
        if owner:
            classes.append("xn-nav-owner")
        if any(page.key == current for page in pages):
            classes.append("is-current")
        links = "".join(_nav_link(page, current) for page in pages)
        parts.append(
            f'<div class="{" ".join(classes)}">'
            f'<button class="xn-nav-trigger" type="button" aria-expanded="false">{_e(name)}</button>'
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


def _session(session: PlatformSession | None, *, login_page: bool = False) -> str:
    if session is None:
        return "" if login_page else '<a class="xn-btn is-small" href="/login">主人登录</a>'
    return (
        f'<span class="xn-session-who">主人 · <b>{_e(session.username)}</b></span>'
        '<button class="xn-btn is-small" type="button" data-logout>退出</button>'
    )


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
) -> str:
    brand = _brand()
    csrf = (
        f'  <meta name="csrf-token" content="{_e(session.csrf_token)}">\n' if session is not None else ""
    )
    links = "".join(
        f'  <link rel="stylesheet" href="{_e(url)}">\n'
        for url in (THEME_CSS, UI_CSS, SHELL_CSS, *stylesheets)
    )
    content = body if layout in {"full", "bare"} else (
        f'<div class="xn-page{" is-wide" if layout == "wide" else ""}">{body}</div>'
    )
    module_attr = f' data-module="{_e(module)}"' if module else ""
    tail = f'  <script src="{_e(SHELL_JS)}" defer></script>\n'
    tail += "".join(f'  <script src="{_e(url)}" defer></script>\n' for url in scripts)
    tail += "".join(f'  <script src="{_e(url)}" type="module"></script>\n' for url in modules)
    if module:
        tail += f'  <script src="{_e(PAGE_JS)}" type="module"></script>\n'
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
        f'<body class="xn-site" data-page="{_e(page_key)}">\n'
        '  <a class="xn-skip" href="#main">跳到正文</a>\n'
        '  <header class="xn-header">\n'
        '    <div class="xn-header-inner">\n'
        f'      <a class="xn-brand" href="/"><span class="xn-brand-seal" aria-hidden="true">{_e(brand[:1])}</span>'
        f'<span class="xn-brand-name">{_e(brand)}</span></a>\n'
        f'      <nav class="xn-nav" id="xn-nav" aria-label="站内导航">{_nav(session, page_key)}</nav>\n'
        f'      <div class="xn-tools">{_theme_switch()}<div class="xn-session">{_session(session, login_page=login_page)}</div></div>\n'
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
) -> str:
    """把已注册页面的正文装进平台框架；插件和平台页面都走这里。"""

    return _document(
        title=f"{_brand()} · {page.title}",
        body=body,
        session=session,
        page_key=page.key,
        layout=layout,
        stylesheets=stylesheets,
        scripts=scripts,
        modules=modules,
        module=module,
    )


def _cards(access: str) -> str:
    blocks: list[str] = []
    for group, pages in grouped_pages(access):  # type: ignore[arg-type]
        cards = "".join(
            f'<a class="xn-card" href="{_e(page.path)}">'
            f'<span class="xn-card-kicker">{_e(group)}</span>'
            f'<span class="xn-card-title">{_e(page.title)}</span>'
            f'<span class="xn-card-meta">{_e(page.audience)} · {_e(page.path)}</span>'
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


def _home_page() -> PageSpec:
    return registry.get("home") or PageSpec("home", "首页", "/")


def render_public_portal(session: PlatformSession | None) -> str:
    """GET /：门户，列出全部公开页面；主人登录后同时列出后台页面。"""

    brand = _brand()
    owner = (
        '<section class="xn-panel"><h2 class="xn-panel-title">后台</h2>'
        f"{_cards('owner')}</section>"
        if session is not None
        else ""
    )
    body = (
        '<section class="xn-hero">'
        f'<p class="xn-eyebrow">{_e(brand)} · 网页平台</p>'
        f'<h1 class="xn-title">{_e(brand)}</h1>'
        '<p class="xn-lede">百科、舆图、战报与洞天工坊都在一处。公开页面无需登录，主人登录后可进入后台。</p>'
        '<div class="xn-hero-actions"><a class="xn-btn is-primary" href="#pages">浏览公开页面</a>'
        + ("" if session is not None else '<a class="xn-btn" href="/login">主人登录</a>')
        + "</div></section>"
        f'<section class="xn-panel" id="pages"><h2 class="xn-panel-title">公开页面</h2>{_cards("public")}</section>'
        f"{owner}"
    )
    return render_page(_home_page(), body=body, session=session)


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
            '<div class="xn-hero-actions"><a class="xn-btn is-primary" href="/admin">进入后台</a>'
            '<a class="xn-btn" href="/">返回门户</a></div>'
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


def render_admin_page(session: PlatformSession) -> str:
    """GET /admin：后台首页，列出主人页面与当前会话。"""

    body = (
        '<section class="xn-hero is-compact"><p class="xn-eyebrow">主人通道</p>'
        f'<h1 class="xn-title">{_e(_brand())} · 后台</h1></section>'
        f'<section class="xn-panel"><h2 class="xn-panel-title">后台页面</h2>{_cards("owner")}</section>'
        '<section class="xn-panel"><h2 class="xn-panel-title">当前会话</h2><dl class="xn-dl">'
        f"<dt>登录名</dt><dd>{_e(session.username)}</dd>"
        f"<dt>internal_id</dt><dd>{_e(session.internal_id)}</dd>"
        f"<dt>过期时间</dt><dd>{_e(session.expires_at_iso)}</dd></dl>"
        '<div class="xn-hero-actions"><button class="xn-btn is-danger" type="button" data-logout>退出登录</button></div>'
        "</section>"
    )
    return render_page(
        PageSpec("admin", "后台", "/admin", access="owner", audience="主人", menu_group="后台"),
        body=body,
        session=session,
    )


def render_entry_page(
    session: PlatformSession,
    spec: PageSpec,
    *,
    description: str,
    target_path: str = "",
    target_label: str = "",
) -> str:
    """主人入口页：说明并指向具体后台。"""

    target = (
        f'<a class="xn-btn is-primary" href="{_e(target_path)}">{_e(target_label or "打开入口")}</a>'
        if target_path
        else ""
    )
    body = (
        '<div class="xn-center"><section class="xn-panel">'
        f'<p class="xn-eyebrow">后台 · {_e(spec.menu_group)}</p><h1 class="xn-title">{_e(spec.title)}</h1>'
        f'<p class="xn-lede">{_e(description)}</p>'
        f'<div class="xn-hero-actions">{target}<a class="xn-btn" href="/admin">返回后台</a></div>'
        "</section></div>"
    )
    return render_page(spec, body=body, session=session)


def render_public_plugin_page(
    page: PageSpec,
    *,
    body: str,
    session: PlatformSession | None,
    layout: Layout = "page",
    stylesheets: tuple[str, ...] = (),
    scripts: tuple[str, ...] = (),
    modules: tuple[str, ...] = (),
    module: str = "",
) -> str:
    """插件页面入口：正文与同源资源装进平台框架。"""

    return render_page(
        page,
        body=body,
        session=session,
        layout=layout,
        stylesheets=stylesheets,
        scripts=scripts,
        modules=modules,
        module=module,
    )


_TITLE_RE = re.compile(r"<title[^>]*>.*?</title>", re.I | re.S)
_HEAD_RE = re.compile(r"<head[^>]*>(.*?)</head>", re.I | re.S)
_BODY_RE = re.compile(r"<body[^>]*>(.*?)</body>", re.I | re.S)
_STYLESHEET_RE = re.compile(r"<link[^>]+rel=[\"']stylesheet[\"'][^>]*href=[\"']([^\"']+)[\"']", re.I)


def render_plugin_page(
    *,
    title: str,
    document: str,
    page_key: str = "",
    session: PlatformSession | None = None,
) -> str:
    """为沿用整页 HTML 的插件装配平台框架（旧接入方式）。"""

    head = _HEAD_RE.search(document)
    stylesheets = tuple(_STYLESHEET_RE.findall(head.group(1))) if head is not None else ()
    body_match = _BODY_RE.search(document)
    body = body_match.group(1) if body_match is not None else document
    return _document(
        title=title,
        body=body,
        session=session,
        page_key=page_key,
        layout="bare",
        stylesheets=stylesheets,
    )


__all__ = [
    "CSP",
    "PAGE_HEADERS",
    "SHELL_CSS",
    "SHELL_JS",
    "page_headers",
    "render_admin_page",
    "render_entry_page",
    "render_login_page",
    "render_page",
    "render_plugin_page",
    "render_public_plugin_page",
    "render_public_portal",
]

"""服务端字符串模板：公开门户、登录页、主人后台与统一页面壳。

不引模板引擎；所有动态值先 html.escape，静态资源走 launch.paths.static_url。
菜单只从 api.pages 注册表生成，公开壳永远不出现 owner 菜单。
"""

from __future__ import annotations

import html
import re

from launch.config import config
from launch.paths import static_url

from .auth import PlatformSession
from .pages import PageSpec, grouped_pages

SHELL_CSS = static_url("platform", "shell.css")
SHELL_JS = static_url("platform", "shell.js")

CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",
}


def _e(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def _brand() -> str:
    return _e(config.project.name or "平台")


def _menu(access: str) -> str:
    groups = grouped_pages(access)  # type: ignore[arg-type]
    if not groups:
        return '<p class="menu-empty">暂无菜单</p>'
    blocks: list[str] = []
    for group, pages in groups:
        links = "".join(
            f'<a class="nav-link" data-page-key="{_e(page.key)}" href="{_e(page.path)}">{_e(page.label)}</a>'
            for page in pages
        )
        blocks.append(
            f'<div class="nav-group"><span class="nav-group-title">{_e(group)}</span>{links}</div>'
        )
    return "".join(blocks)


def _cards(access: str) -> str:
    groups = grouped_pages(access)  # type: ignore[arg-type]
    blocks: list[str] = []
    for group, pages in groups:
        cards = "".join(
            (
                f'<a class="page-card" data-page-key="{_e(page.key)}" href="{_e(page.path)}">'
                f'<span class="page-card-group">{_e(group)}</span>'
                f'<strong>{_e(page.title)}</strong>'
                f'<span class="page-card-meta">受众：{_e(page.audience)}</span>'
                f'<span class="page-card-path">{_e(page.path)}</span>'
                "</a>"
            )
            for page in pages
        )
        blocks.append(
            f'<section class="page-group" aria-labelledby="group-{_e(access)}-{_e(group)}">'
            f'<h2 class="page-group-title" id="group-{_e(access)}-{_e(group)}">{_e(group)}</h2>'
            f'<div class="page-grid">{cards}</div>'
            "</section>"
        )
    return "".join(blocks)


def _session_bar(session: PlatformSession | None, *, context: str) -> str:
    if session is None:
        if context == "admin":
            return '<a class="session-link" href="/login">主人登录</a>'
        return '<a class="session-link" href="/login">主人登录</a>'

    who = f'<span class="session-who">已登录：{_e(session.username)}</span>'
    if context == "admin":
        return (
            who
            + '<a class="session-link" href="/">返回门户</a>'
            + '<button class="session-button" type="button" data-logout>退出</button>'
        )
    return (
        who
        + '<a class="session-link" href="/admin">管理后台</a>'
        + '<button class="session-button" type="button" data-logout>退出</button>'
    )


def _head(title: str, session: PlatformSession | None, extra_head: str = "") -> str:
    csrf = ""
    if session is not None:
        csrf = f'<meta name="csrf-token" content="{_e(session.csrf_token)}">'
    return (
        "<!doctype html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        '  <meta name="color-scheme" content="dark">\n'
        f"  <title>{_e(title)}</title>\n"
        f"  {csrf}\n"
        f'  <link rel="stylesheet" href="{_e(SHELL_CSS)}">\n'
        f"{extra_head}"
        "</head>\n"
    )


def _shell(
    *,
    title: str,
    body: str,
    session: PlatformSession | None,
    context: str,
    page_key: str = "",
    extra_head: str = "",
    embedded_document: bool = False,
) -> str:
    if context == "admin":
        nav_label = "后台菜单"
        menu = _menu("owner")
        body_class = "site-body is-admin"
    elif context == "login":
        nav_label = "站内导航"
        menu = _menu("public")
        body_class = "site-body is-login"
    else:
        nav_label = "公开菜单"
        menu = _menu("public")
        body_class = "site-body"
    if embedded_document:
        main_open = '<div id="main" class="site-main legacy-main" tabindex="-1">'
        main_close = "</div>"
        footer_note = ""
    else:
        main_open = '<main id="main" class="site-main">'
        main_close = "</main>"
        footer_note = '<span class="footer-muted">页面内容由各业务页提供；后台入口仅对主人开放。</span>\n'
    return (
        _head(title, session, extra_head)
        + f'<body class="{body_class}" data-page="{_e(page_key)}">\n'
        '  <a class="skip-link" href="#main">跳到正文</a>\n'
        '  <header class="site-header">\n'
        '    <div class="header-inner">\n'
        f'      <a class="brand" href="/"><span class="brand-name">{_brand()}</span><span class="brand-sub">平台入口</span></a>\n'
        f'      <nav class="site-nav" aria-label="{_e(nav_label)}">{menu}</nav>\n'
        f'      <div class="session-bar">{_session_bar(session, context=context)}</div>\n'
        "    </div>\n"
        "  </header>\n"
        f"  {main_open}\n"
        f"{body}\n"
        f"  {main_close}\n"
        '  <footer class="site-footer">\n'
        f'    <span>{_brand()} · 统一入口</span>\n'
        f"    {footer_note}"
        "  </footer>\n"
        f'  <script src="{_e(SHELL_JS)}" defer></script>\n'
        "</body>\n"
        "</html>\n"
    )


def render_public_portal(session: PlatformSession | None) -> str:
    """GET /：公开门户壳，只生成公开菜单。"""

    body = (
        '<section class="hero">\n'
        f'  <p class="eyebrow">{_brand()} · 网页平台</p>\n'
        f"  <h1>{_brand()}，从这里入世</h1>\n"
        '  <p class="lede">百科、舆图、战报与洞天工坊都在一处。公开页无需登录；'
        '主人登录后可进入后台入口。</p>\n'
        '  <div class="hero-actions">'
        '<a class="button primary" href="#pages">浏览公开页面</a>'
        '<a class="button ghost" href="/login">主人登录</a>'
        "</div>\n"
        "</section>\n"
        '<section class="panel" id="pages">\n'
        '  <div class="panel-head"><h2>公开页面</h2><p>菜单由页面注册表生成。</p></div>\n'
        f"  {_cards('public')}\n"
        "</section>\n"
    )
    return _shell(
        title=f"{config.project.name} · 门户",
        body=body,
        session=session,
        context="public",
        page_key="home",
    )


def render_login_page(
    session: PlatformSession | None,
    *,
    next_path: str = "",
    disabled_reason: str = "",
) -> str:
    """GET /login：公开登录壳；未配置时明确展示“登录关闭”。"""

    if session is not None:
        content = (
            '<section class="panel narrow">\n'
            "  <h2>已经登录</h2>\n"
            f'  <p class="muted">当前身份：{_e(session.username)}（{_e(session.internal_id)}）。</p>\n'
            '  <p><a class="button primary" href="/admin">进入后台入口</a> '
            '<a class="button ghost" href="/">返回门户</a></p>\n'
            "</section>\n"
        )
    elif disabled_reason:
        content = (
            '<section class="panel narrow">\n'
            "  <h2>主人登录尚未启用</h2>\n"
            f'  <p class="error-text">{_e(disabled_reason)}。</p>\n'
            '  <p class="muted">请部署者在 .env 中配置 WEB_CONSOLE_PASSWORD 与 OWNER_INTERNAL_ID 后重启服务。</p>\n'
            '  <p><a class="button ghost" href="/">返回门户</a></p>\n'
            "</section>\n"
        )
    else:
        content = (
            '<section class="panel narrow">\n'
            '  <p class="eyebrow">主人通道</p>\n'
            "  <h2>登录后台入口</h2>\n"
            '  <p class="muted">用户名填写主人列表中的 internal_id 或 QQ 号；密码是全体主人共享的网页密码。</p>\n'
            '  <form class="login-form" data-login-form action="/login" method="post" autocomplete="on">\n'
            f'    <input type="hidden" name="next" value="{_e(next_path)}">\n'
            '    <label class="field"><span>用户名</span>'
            '<input name="username" type="text" autocomplete="username" required autofocus></label>\n'
            '    <label class="field"><span>密码</span>'
            '<input name="password" type="password" autocomplete="current-password" required></label>\n'
            '    <button class="button primary" type="submit">登录</button>\n'
            '    <p class="form-status" data-login-status role="status" aria-live="polite"></p>\n'
            "  </form>\n"
            '  <p class="muted small">连续失败会触发限速；本页不提供注册、找回密码或配置编辑。</p>\n'
            "</section>\n"
        )
    body = f'<div class="center-stage">{content}</div>'
    return _shell(
        title=f"{config.project.name} · 主人登录",
        body=body,
        session=session,
        context="login",
        page_key="login",
    )


def render_admin_page(session: PlatformSession) -> str:
    """GET /admin：owner 壳，只生成 owner 菜单。"""

    body = (
        '<section class="hero compact">\n'
        '  <p class="eyebrow">主人通道</p>\n'
        f"  <h1>{_brand()} · 后台入口</h1>\n"
        "</section>\n"
        '<section class="panel">\n'
        '  <div class="panel-head"><h2>后台菜单</h2></div>\n'
        f"  {_cards('owner')}\n"
        "</section>\n"
        '<section class="panel">\n'
        '  <div class="panel-head"><h2>当前会话</h2></div>\n'
        '  <dl class="session-detail">\n'
        f"    <div><dt>登录名</dt><dd>{_e(session.username)}</dd></div>\n"
        f"    <div><dt>internal_id</dt><dd>{_e(session.internal_id)}</dd></div>\n"
        f"    <div><dt>过期时间</dt><dd>{_e(session.expires_at_iso)}</dd></div>\n"
        "  </dl>\n"
        '  <button class="button danger" type="button" data-logout>退出登录</button>\n'
        "</section>\n"
    )
    return _shell(
        title=f"{config.project.name} · 平台后台",
        body=body,
        session=session,
        context="admin",
        page_key="admin",
    )


def render_entry_page(
    session: PlatformSession,
    spec: PageSpec,
    *,
    description: str,
    target_path: str = "",
    target_label: str = "",
) -> str:
    """owner 入口页：先通过统一壳与 require_owner，再指向具体后台。"""

    target = ""
    if target_path:
        target = (
            f'<p><a class="button primary" href="{_e(target_path)}">{_e(target_label or "打开入口")}</a></p>\n'
        )
    body = (
        '<div class="center-stage">\n'
        '<section class="panel narrow">\n'
        f'  <p class="eyebrow">后台入口 · {_e(spec.menu_group)}</p>\n'
        f"  <h2>{_e(spec.title)}</h2>\n"
        f'  <p class="muted">{_e(description)}</p>\n'
        f"  {target}"
        '  <p><a class="button ghost" href="/admin">返回后台菜单</a></p>\n'
        "</section>\n"
        "</div>\n"
    )
    return _shell(
        title=f"{config.project.name} · {spec.title}",
        body=body,
        session=session,
        context="admin",
        page_key=spec.key,
    )


def render_public_plugin_page(
    page: PageSpec,
    *,
    body: str,
    session: PlatformSession | None,
    stylesheets: tuple[str, ...] = (),
    scripts: tuple[str, ...] = (),
    modules: tuple[str, ...] = (),
) -> str:
    """把组件正文和同源资源装入公开平台壳。"""

    head = "".join(f'<link rel="stylesheet" href="{_e(url)}">\n' for url in stylesheets)
    body += "".join(f'<script src="{_e(url)}" defer></script>\n' for url in scripts)
    body += "".join(f'<script src="{_e(url)}" type="module"></script>\n' for url in modules)
    return _shell(
        title=f"{config.project.name} · {page.title}",
        body=body,
        session=session,
        context="public",
        page_key=page.key,
        extra_head=head,
        embedded_document=True,
    )


_TITLE_RE = re.compile(r"<title[^>]*>.*?</title>", re.I | re.S)
_HEAD_RE = re.compile(r"<head[^>]*>(.*?)</head>", re.I | re.S)
_BODY_RE = re.compile(r"<body[^>]*>(.*?)</body>", re.I | re.S)


def render_plugin_page(
    *,
    title: str,
    document: str,
    page_key: str = "",
    session: PlatformSession | None = None,
) -> str:
    """为插件 HTML 正文或完整文档装配公开平台壳。"""

    match = _HEAD_RE.search(document)
    head = _TITLE_RE.sub("", match.group(1)) + "\n" if match is not None else ""
    body_match = _BODY_RE.search(document)
    body = body_match.group(1) if body_match is not None else document
    return _shell(
        title=title,
        body=body,
        session=session,
        context="public",
        page_key=page_key,
        extra_head=head,
        embedded_document=body_match is not None,
    )


__all__ = [
    "CSP",
    "PAGE_HEADERS",
    "SHELL_CSS",
    "SHELL_JS",
    "render_admin_page",
    "render_entry_page",
    "render_plugin_page",
    "render_login_page",
    "render_public_plugin_page",
    "render_public_portal",
]

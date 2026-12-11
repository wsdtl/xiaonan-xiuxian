"""判据 架构-页面文档

域：架构
规则来源：文档/架构/页面/README.md、代码边界地图.md。
判什么：每个 PageContribution 都有一页纸，且写清 key、路由与页面资源。
不判什么：文案正确性、页面视觉、领域规则。
覆盖：COVERS 声明页面清单与页面文档目录。
"""

from __future__ import annotations

import asyncio
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi import FastAPI

from api import PageSpec, PluginWeb
from api import page_contrib
from plugins.xiuxian.game.pages import web_pages

COVERS = (
    "main.py", "launch/load_router.py", "api/", "assist_router/",
    "plugins/xiuxian/game/pages.py", "plugins/xiuxian/game/api/",
    "文档/架构/页面/",
)
ALWAYS = True

ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "文档" / "架构" / "页面"


def test_every_page_has_a_code_map():
    missing: list[str] = []
    for contribution in web_pages():
        spec = contribution.spec
        path = DOCS / f"{spec.key}.md"
        if not path.is_file():
            missing.append(spec.key)
            continue
        text = path.read_text(encoding="utf-8")
        if spec.path not in text:
            missing.append(f"{spec.key} (path)")
        if not contribution.module or contribution.module not in text:
            missing.append(f"{spec.key} (module)")
    assert missing == [], "页面缺少一页纸或资源说明：" + ", ".join(sorted(missing))


async def _get(app, path, query=b"", *, headers=(), method="GET", body=b""):
    messages = []

    async def receive():
        return {"type": "http.request", "body": body}

    async def send(message):
        messages.append(message)

    await app({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "scheme": "http", "method": method, "path": path, "query_string": query,
        "headers": list(headers), "server": ("localhost", 80), "client": ("127.0.0.1", 1),
    }, receive, send)
    start = messages[0]
    body = b"".join(message.get("body", b"") for message in messages[1:])
    return start["status"], dict(start["headers"]), body


class _Stylesheets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        href = attributes.get("href", "")
        if tag == "link" and attributes.get("rel") == "stylesheet" and href.startswith("/g/xiuxian/web/"):
            self.paths.append(href)


def test_platform_routes_and_plugin_stylesheets():
    from main import create_app

    app = create_app()
    route_counts = Counter(
        (method, route.path) for route in app.routes for method in (getattr(route, "methods", None) or ())
    )
    for method, path in (
        ("GET", "/"), ("POST", "/login"), ("GET", "/admin/console"),
        ("GET", "/battle/{report_id}"), ("GET", "/baike"),
        ("GET", "/baike/data"), ("GET", "/battle/{report_id}/data"),
    ):
        assert route_counts[method, path] == 1

    async def check():
        for page in app.state.page_registry.by_access("public"):
            path = page.path.replace("{report_id}", "sample-id")
            status, _, body = await _get(app, path)
            assert status == 200 and b'data-surface="public"' in body, path
        expected = {
            "/baike": "baike", "/astral": "astral", "/world-map": "world-map",
            "/info": "info", "/assembly": "assembly",
        }
        for page, folder in expected.items():
            status, _, body = await _get(app, page)
            assert status == 200
            parser = _Stylesheets()
            parser.feed(body.decode())
            assert parser.paths == [f"/g/xiuxian/web/{folder}/style.css"]
            asset_status, headers, _ = await _get(app, parser.paths[0])
            assert asset_status == 200 and headers[b"cache-control"] == b"no-cache"
        for path, expected_status in (
            ("/g/xiuxian/baike", 404), ("/g/xiuxian/web/battle/detail.html", 404),
            ("/admin", 303), ("/admin/console", 303), ("/assist-router", 303),
            ("/api/session", 401), ("/admin/console/api/recent", 401),
            ("/assist-router/identity/accounts", 401),
        ):
            status, _, _ = await _get(app, path)
            assert status == expected_status, path

    asyncio.run(check())


def test_plugin_owner_pages_require_session(monkeypatch):
    from api import deps
    from api.auth import PlatformSession

    pages = (
        page_contrib.PageContribution(PageSpec("owner-test", "测试", "/owner-test", access="owner", surface="admin", plugin="test"), "菜单正文"),
        page_contrib.PageView(PageSpec("owner-view", "测试", "/owner-test/{item}", access="owner", surface="admin", parent="owner-test", plugin="test"), "详情正文"),
    )
    app = FastAPI()
    page_contrib.install(app, (page_contrib.WebContribution("test", pages=pages),))

    async def check():
        for path, body_text in (("/owner-test", "菜单正文"), ("/owner-test/item", "详情正文")):
            status, headers, body = await _get(app, path, b"tab=one")
            assert status == 303 and headers[b"cache-control"] == b"no-store"
            assert headers[b"location"] == f"/login?next={path}%3Ftab%3Done".encode()
            assert body_text.encode() not in body
        session = PlatformSession(session_id="test", username="222e", internal_id="222e", csrf_token="test", created_at=0, expires_at=1)
        monkeypatch.setattr(deps, "current_session", lambda request: session)
        for path, body_text in (("/owner-test", "菜单正文"), ("/owner-test/item", "详情正文")):
            status, headers, body = await _get(app, path)
            assert status == 200 and headers[b"cache-control"] == b"no-store"
            assert body_text.encode() in body

    asyncio.run(check())


def test_web_registration_isolated_between_app_factories(monkeypatch):
    from main import create_app, config

    from dataclasses import replace
    import launch.load_router as loader

    original = config.router
    monkeypatch.setattr(loader, "config", replace(config, router=replace(original, router_folders=["api", "plugins.xiuxian.game.api"])))
    enabled = create_app()
    monkeypatch.setattr(loader, "config", replace(config, router=replace(original, router_folders=["api"])))
    disabled = create_app()
    assert enabled.state.page_registry is not disabled.state.page_registry
    with pytest.raises(RuntimeError, match="封存"):
        enabled.state.page_registry.register(PageSpec("late", "迟到", "/late"))

    async def check():
        for app, available in ((enabled, True), (disabled, False), (enabled, True)):
            _, _, home = await _get(app, "/")
            assert (b'href="/baike"' in home) is available
            assert b'href="/battle/{report_id}"' not in home
            status, headers, body = await _get(app, "/battle/sample-id")
            assert status == (200 if available else 404)
            if available:
                assert b'data-page="battle"' in body and b'/battle/enhance.css' in body
                assert headers[b"cache-control"] == b"no-store"
            for route in ("/baike/data", "/battle/{report_id}/data"):
                assert (route in app.openapi()["paths"]) is available
            assert (await _get(app, "/g/xiuxian/web/baike/style.css"))[0] == (200 if available else 404)

    asyncio.run(check())


def test_registration_rejects_conflicts_and_invalid_assets():
    def page(key, path, module=""):
        return page_contrib.PageView(PageSpec(key, key, path, plugin="demo"), "正文", module=module)

    for records, message in (
        ((page("one", "/sample/{a}"), page("two", "/sample/{b:str}")), "路径冲突"),
        ((page("one", "/sample", "../private.js"),), "资源路径无效"),
        ((page("one", "/static/sample"),), "占用静态资源前缀"),
        ((page_contrib.PageContribution(PageSpec("one", "测试", "/sample", plugin="demo", access="owner"), "正文"),), "页面域与权限不匹配"),
        ((page_contrib.PageContribution(PageSpec("one", "测试", "/sample", plugin="demo", surface="admin"), "正文"),), "页面域与权限不匹配"),
    ):
        app = FastAPI()
        with pytest.raises(ValueError, match=message):
            page_contrib.install(app, (page_contrib.WebContribution("demo", pages=records),))
        assert not hasattr(app.state, "page_registry")


def test_admin_content_and_endpoint_policy(monkeypatch):
    import json
    from main import create_app
    from api.auth import PlatformSession
    from api.deps import PAGE_MEDIA_TYPE, service

    app = create_app()
    session = PlatformSession(session_id="fixture", username="tester", internal_id="222e", csrf_token="fixture-csrf", created_at=0, expires_at=1)
    monkeypatch.setattr(service, "require", lambda key: session if key == session.session_id else None)
    accept = (b"accept", PAGE_MEDIA_TYPE.encode())
    cookie = (b"cookie", b"xiaonan_session=fixture")

    async def check():
        for path in ("/", "/baike", "/battle/sample-id"):
            for headers, entry in (((), b'/login'), ((cookie,), b'/admin')):
                status, _, html = await _get(app, path, headers=headers)
                assert status == 200 and b'data-surface="public"' in html
                assert html.count(b'href="' + entry + b'"') == 1
                for private in (b'/admin/console', b'/assist-router', b'data-logout',
                                b'fixture-csrf', b'xn-session-who', b'data-admin-link'):
                    assert private not in html
                assert b'href="/baike"' in html
        status, _, login = await _get(app, "/login", b"next=/admin/console%3Ftab%3Dgroups")
        assert status == 200 and b'data-surface="login"' in login
        assert b'href="/baike"' not in login and b'href="/assist-router"' not in login
        for path, key in (("/admin", "admin"), ("/admin/console", "console"),
                          ("/assist-router", "identity"), ("/assist-router/", "identity")):
            status, headers, _ = await _get(app, path, b"tab=groups")
            assert status == 303 and headers[b"location"].endswith(b"%3Ftab%3Dgroups")
            status, headers, _ = await _get(app, path, headers=(accept,))
            assert status == 401 and headers[b"vary"] == b"Accept"
            status, headers, html = await _get(app, path, headers=(cookie,))
            assert status == 200 and headers[b"vary"] == b"Accept"
            assert b'data-surface="admin"' in html and b'data-admin="true"' in html
            assert b'data-menu-key="identity"' in html and b'data-logout' in html
            assert b'content="fixture-csrf"' in html and b'href="/baike"' not in html
            assert b'class="xn-brand" href="/admin"' in html
            if key == "console":
                assert b'id="review-submit"' in html and b'id="review-cancel"' in html
            if key == "identity":
                assert b'id="binding-dialog"' in html and b'id="binding-form"' in html
            status, headers, body = await _get(app, path, headers=(cookie, accept))
            assert status == 200 and headers[b"cache-control"] == b"no-store"
            assert headers[b"content-type"] == accept[1] and headers[b"vary"] == b"Accept"
            page = json.loads(body)
            assert page["key"] == page["active_menu"] == key
            assert page["path_params"] == {} and page["body"] and page["title"]
        for headers in ((), ((b"cookie", b"xiaonan_session=expired-fixture"),)):
            assert (await _get(app, "/admin/console/api/recent", headers=headers))[0] == 401
            assert (await _get(app, "/admin/console/execute", headers=headers, method="POST"))[0] == 401
        assert (await _get(app, "/admin/console/api/recent", headers=(cookie,)))[0] == 200
        for headers in ((cookie,), (cookie, (b"x-csrf-token", b"fixture-csrf"), (b"origin", b"https://other.invalid"))):
            assert (await _get(app, "/admin/console/execute", headers=headers, method="POST"))[0] == 403
        status, _, _ = await _get(app, "/admin/console/execute", headers=(cookie, (b"x-csrf-token", b"fixture-csrf")), method="POST")
        assert status == 400  # 进入处理函数的空命令校验，无实际命令执行。

    asyncio.run(check())


def test_plugin_stylesheets_reject_a_bare_string():
    for declare in (PluginWeb.page, PluginWeb.view):
        with pytest.raises(TypeError, match="stylesheets"):
            declare(body="正文", stylesheets="style.css")(
                lambda: PageSpec("bad-styles", "测试", "/bad-styles/{item}")
            )

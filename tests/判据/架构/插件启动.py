"""判据 架构｜从正式应用入口验证插件装配及平台静态资源归属。"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

COVERS = (
    "main.py", "build.py", "launch/plugins.py", "launch/load_router.py",
    "launch/adapter/shared_dispatch.py", "launch/adapter/local/handler.py",
    "launch/adapter/command_guard.py",
    "launch/adapter/qq_protocol/processor.py", "launch/adapter/qq_protocol/rules.py",
    "launch/adapter/registry.py",
    "plugins/xiuxian/__init__.py", "plugins/xiuxian/game/paths.py",
    "plugins/xiuxian/game/app.py", "plugins/xiuxian/game/startup/active_recovery.py",
    "plugins/xiuxian/game/cmd/command.py",
)
ROOT = Path(__file__).resolve().parents[3]

CHECK = r"""
import asyncio
import sys
from launch.config import config
from main import create_app

keys = sys.argv[1]
config.custom["PLUGINS_ENABLED"] = keys
from dataclasses import replace
object.__setattr__(config, "router", replace(config.router,
    modules=[], module_groups=[], router_folders=["assist_router", "api"],
    router_groups=[], router_child_folders=[]))
if keys == '["missing_plugin"]':
    try:
        create_app()
    except ValueError as exc:
        assert "missing_plugin" in str(exc)
    else:
        raise AssertionError("缺失插件应阻止启动")
    raise SystemExit(0)

app = create_app()
assert ("plugins.xiuxian" in sys.modules) == ("xiuxian" in keys)
assert ("plugins.status" in sys.modules) == ("status" in keys)
from launch.adapter.local import LocalEventHandler
assert bool(LocalEventHandler.command_rules.get("status")) == ("status" in keys)
assert all(rule.metadata["plugin"] == "status" for rule in LocalEventHandler.command_rules.get("status", ()))
assert all("plugin" not in rule.metadata for rule in LocalEventHandler.command_rules["bq"])
if "xiuxian" in keys:
    assert all(rule.metadata["plugin"] == "xiuxian" for rule in LocalEventHandler.fullmatch_rules["人物"])
    from importlib import import_module
    for name in ("查看与工具.地图", "查看与工具.查看", "战斗.战报"):
        site = import_module(f"plugins.xiuxian.game.cmd.{name}.site")
        assert site.INDEX_HTML.is_file(), site.INDEX_HTML

async def get(path):
    messages = []
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}
    async def send(message):
        messages.append(message)
    await app({
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1", "method": "GET", "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": b"",
        "root_path": "", "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 51000), "server": ("testserver", 80),
    }, receive, send)
    start = messages[0]
    return start["status"], dict(start["headers"])

async def check():
    assert (await get("/"))[0] == 200
    for asset in ("shell.css", "shell.js"):
        status, headers = await get("/static/platform/" + asset)
        assert status == 200, (keys, asset)
        assert headers[b"cache-control"] == b"no-cache"
        assert (await get("/g/xiuxian/static/platform/" + asset))[0] == 404
    for url in ("/world-map", "/g/xiuxian/world-map"):
        assert (await get(url))[0] == (200 if "xiuxian" in keys else 404)

asyncio.run(check())
"""


@pytest.mark.parametrize(
    "keys", (
        '[]', '["status"]', '["xiuxian"]', '["xiuxian","status"]',
        '["status","xiuxian"]', '["missing_plugin"]',
    )
)
def test_real_app_uses_plugin_allowlist(keys):
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", CHECK, keys],
        cwd=ROOT,
        env={**os.environ, "GAME_TEST_MODE": "1", "DEFAULT_PLUGIN": "status"},
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_release_rejects_broken_template_before_replacing_existing_build(monkeypatch, tmp_path):
    import build

    release = tmp_path / "BUILD"
    release.mkdir()
    keep = release / "previous-release.txt"
    keep.write_text("previous release", encoding="utf-8")
    templates = tmp_path / "plugins" / "xiuxian" / "templates"
    templates.mkdir(parents=True)
    (templates / "网页片段.md").write_text("{{ include _缺失 }}", encoding="utf-8")
    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setattr(build, "BUILD", release)

    with pytest.raises(SystemExit, match=r"打包模板校验失败 .*网页片段\.md.*_缺失"):
        build.pack(with_tools=False, with_tests=False, with_docs=False)
    assert keep.read_text(encoding="utf-8") == "previous release"


@pytest.mark.parametrize("copied", (None, "内容被截断"))
def test_release_rejects_missing_or_changed_packaged_template(monkeypatch, tmp_path, copied):
    import build

    template = Path("plugins/xiuxian/templates/人物.md")
    source = tmp_path / template
    source.parent.mkdir(parents=True)
    source.write_text("# 人物", encoding="utf-8")
    release = tmp_path / "BUILD"

    def copy_plugins(name, with_docs):
        assert name == "plugins"
        if copied is None:
            return 0
        target = release / template
        target.parent.mkdir(parents=True)
        target.write_text(copied, encoding="utf-8")
        return 1

    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setattr(build, "BUILD", release)
    monkeypatch.setattr(build, "BODY", ("plugins",))
    monkeypatch.setattr(build, "_check_release_images", lambda: None)
    monkeypatch.setattr(build, "_copytree", copy_plugins)
    with pytest.raises(SystemExit, match=r"打包模板与源码不一致：.*人物\.md"):
        build.pack(with_tools=False, with_tests=False, with_docs=False)
    assert not (release / "构建信息.json").exists()


def test_release_package_starts_in_an_isolated_directory(monkeypatch, tmp_path):
    import build

    release = tmp_path / "release"
    monkeypatch.setattr(build, "BUILD", release)
    info = build.pack(with_tools=False, with_tests=False, with_docs=False)
    retired = info["覆盖更新时移除的旧文件"]
    template_prefix = "plugins/xiuxian/templates/"
    retired_templates = {name for name in retired if name.startswith(template_prefix)}
    assert len(retired_templates) == 83
    assert {
        f"{template_prefix}{name}.md"
        for name in ("位置", "天道后台", "查看-命中", "演阵台-页面", "网页资源关闭-成功")
    } <= retired_templates
    assert set(retired) - retired_templates == {
        "assist_router/templates/绑定-回执.md",
        "message/registry.py",
        "message/namespaces.py",
        "message/dispatch.py",
        "plugins/xiuxian/game/core/combat/presentation.py",
        "plugins/xiuxian/game/core/innate_treasure/presentation.py",
        "plugins/xiuxian/game/cmd/行动/roster.py",
        "plugins/xiuxian/game/web/shell.py",
        "plugins/xiuxian/data/玩法/关系/道侣结交/展示/规则/文本.json",
        "plugins/xiuxian/data/玩法/宗门/宗门事务/展示/产出通用.json",
        "plugins/xiuxian/data/基础/展示/文本.json",
        "plugins/xiuxian/data/玩法/宗门/宗门事务/展示/炼制通用.json",
        "plugins/xiuxian/data/玩法/宗门/万珍殿/展示/文本.json",
        "plugins/xiuxian/data/玩法/修行/人物培养/展示/装配台.json",
        "plugins/xiuxian/data/玩法/修行/先天灵宝/展示/文本.json",
        "plugins/xiuxian/data/玩法/宗门/演阵台/展示/文本.json",
        "plugins/xiuxian/data/玩法/特殊地点/裂天原/展示/文本.json",
        "plugins/xiuxian/data/玩法/查看与工具/网页资源开关/展示/工具.json",
        "plugins/xiuxian/data/玩法/行动/交易/展示/文本.json",
        "plugins/xiuxian/data/角色/展示/敌人/文本.json",
        "plugins/xiuxian/data/战斗/展示/我的战报/文本.json",
        "plugins/xiuxian/data/玩法/宗门/灵田/展示/文本.json",
        "plugins/xiuxian/data/世界/内容/宗门芥子空间/展示/文本.json",
        "plugins/xiuxian/data/玩法/修行/自动用药/展示/文本.json",
        "plugins/xiuxian/data/玩法/修行/人物培养/展示/文本.json",
        "plugins/xiuxian/data/世界/展示/规则/图标.json",
        "plugins/xiuxian/data/世界/展示/规则/文本.json",
    }
    assert all(not (release / name).exists() for name in info["覆盖更新时移除的旧文件"])
    assert set(info["覆盖更新时移除的旧代码目录"]) == {
        "message/renderers", "message/templates", "plugins/xiuxian/legacy_display",
        "plugins/xiuxian/static/game-console", "static/game-console",
    }
    assert all(not (release / name).exists() for name in info["覆盖更新时移除的旧代码目录"])
    for name in ("console.js", "console.css"):
        assert (release / "static" / "platform" / name).is_file()
    assert not (release / "database").exists()
    assert not (release / "plugins" / "xiuxian" / "database").exists()
    assert not (release / "launch" / "runtime").exists()
    assert (release / "plugins" / "xiuxian" / "game" / "core" / "database" / "__init__.py").is_file()
    template_roots = (
        *(plugin / "templates" for plugin in (ROOT / "plugins").iterdir() if plugin.is_dir()),
    )
    expected_templates = {
        path.relative_to(ROOT): path.read_bytes()
        for directory in template_roots
        for path in directory.rglob("*.md")
        if path.is_file()
    }
    assert expected_templates
    packaged_markdown = {
        path.relative_to(release): path.read_bytes()
        for path in release.rglob("*.md")
        if path.is_file()
    }
    assert packaged_markdown.keys() == expected_templates.keys()
    for path, content in expected_templates.items():
        assert packaged_markdown[path] == content, path
    build.self_check()


def test_plugin_selection_precedes_block_in_both_drivers(monkeypatch):
    import asyncio

    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol import processor
    from launch.adapter.qq_protocol.event import QqMessageEvent
    from launch.adapter.qq_protocol.rules import QqCommandRegistry
    from launch.config import config

    monkeypatch.setitem(config.custom, "PLUGINS_ENABLED", '["alpha", "beta"]')
    monkeypatch.setitem(config.custom, "DEFAULT_PLUGIN", "alpha")
    monkeypatch.setitem(config.custom, "GROUP_PLUGINS", '{"group-code":"beta"}')
    monkeypatch.setattr(LocalEventHandler, "fullmatch_rules", {})
    registry = QqCommandRegistry()
    monkeypatch.setattr(processor, "registry", registry)
    monkeypatch.setattr(processor, "resolve_internal_id", lambda **_: "222e")
    monkeypatch.setattr(processor, "resolve_identity_profile", lambda **_: {"group_id": "group-code"})
    seen = []

    async def alpha():
        seen.append("alpha")

    async def beta():
        seen.append("beta")

    async def platform():
        seen.append("platform")

    for register in (LocalEventHandler._register_fullmatch_command, registry.register_fullmatch):
        register("同名判据", alpha, 10, True, {"plugin": "alpha"})
        register("同名判据", beta, 90, True, {"plugin": "beta"})
        register("平台判据", platform, 10, True)

    async def run():
        await LocalEventHandler.dispatch(game_user_id="222e", raw_message="同名判据")
        event = QqMessageEvent("GROUP_AT_MESSAGE_CREATE", "event-id", "message-id",
                               "同名判据", "user-openid", "group-openid", 1, {})
        assert await processor.process_message_event(event)
        monkeypatch.setitem(config.custom, "GROUP_PLUGINS", '{"group-code":"disabled"}')
        assert not await processor.process_message_event(event)
        from dataclasses import replace
        assert await processor.process_message_event(replace(event, content="平台判据"))

    asyncio.run(run())
    assert seen == ["alpha", "beta", "platform"]


@pytest.mark.parametrize("failure", ("exception", "invalid_result", "unknown_identity"))
def test_platform_command_rejection_keeps_callbacks_unexecuted(monkeypatch, failure):
    import asyncio
    from types import SimpleNamespace

    import message.gateway as gateway
    from launch.adapter.command_guard import register_command_guard, unregister_command_guard
    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol import processor
    from launch.adapter.qq_protocol.event import QqMessageEvent
    from launch.adapter.qq_protocol.render import render_qq_message
    from launch.adapter.qq_protocol.rules import QqCommandRegistry

    def fail_if_executed():
        pytest.fail("被拒绝的命令执行了业务回调")

    async def guard(_context):
        if failure == "exception":
            raise RuntimeError("守卫故障判据")
        if failure == "unknown_identity":
            pytest.fail("QQ 身份未解析时执行了命令守卫")
        return None

    command = "平台拒绝判据"
    monkeypatch.setattr(LocalEventHandler, "fullmatch_rules", {})
    LocalEventHandler.fullmatch(command)(fail_if_executed)
    registry = QqCommandRegistry()
    registry.register_fullmatch(command, fail_if_executed, 10, True)
    monkeypatch.setattr(processor, "registry", registry)
    monkeypatch.setattr(
        processor, "resolve_internal_id",
        lambda **_: "" if failure == "unknown_identity" else "222e",
    )
    event = QqMessageEvent(
        "GROUP_AT_MESSAGE_CREATE", "event-id", "message-id", command,
        "user-openid", "group-openid", 1, {},
    )
    sent = []

    async def capture(message, **options):
        sent.append((render_qq_message(message), options))
        return True

    async def run():
        if failure != "unknown_identity":
            local = await LocalEventHandler.dispatch(game_user_id="222e", raw_message=command)
            assert local.matched
            (reply,) = local.replies
            assert reply.message.kind == "text"
            pass  # 文本不设断言

        with monkeypatch.context() as options:
            options.setattr(gateway, "_gateway", SimpleNamespace(send_message=capture))
            assert await processor.process_message_event(event)

        ((payload, options),) = sent
        if failure == "unknown_identity":
            pass  # 文本不设断言
            assert options["target"].delivery_target_id == event.group_openid
            assert options["target"].driver_target is event
        else:
            assert payload == {"kind": "text", "content": reply.message.content}

    register_command_guard(command, guard, priority=1000)
    try:
        asyncio.run(run())
    finally:
        unregister_command_guard(command)


def test_failed_plugin_setup_removes_registrations(monkeypatch, tmp_path):
    from types import SimpleNamespace

    import api
    from api.pages import unregister_component
    from launch.adapter import MessageHandler
    from launch.adapter.local import LocalEventHandler
    from launch.config import config
    from launch.on_event import OnEvent
    from launch.plugins import PluginRuntime
    from launch.schedulers import Scheduler

    folder = tmp_path / "broken"
    folder.mkdir()
    (folder / "__init__.py").touch()
    monkeypatch.setitem(config.custom, "PLUGINS_ENABLED", '["broken"]')
    baseline = (list(OnEvent.connect_list), list(OnEvent.disconnect_list), list(Scheduler.jobs))

    def setup():
        MessageHandler.fullmatch("故障判据")(lambda: None)
        api.register_page(api.PageSpec("broken-test", "故障页", "/g/broken/test", plugin="broken"))
        OnEvent.connect()(lambda: None)
        OnEvent.disconnect()(lambda: None)
        Scheduler.job("interval", minutes=30, id="broken-test")(lambda: None)
        raise RuntimeError("setup failed")

    monkeypatch.setattr("launch.plugins.importlib.import_module", lambda _: SimpleNamespace(setup=setup))
    runtime = PluginRuntime(root=tmp_path)
    with pytest.raises(RuntimeError, match="setup failed"):
        runtime.load(remove_pages=unregister_component)
    assert not LocalEventHandler.fullmatch_rules.get("故障判据")
    assert api.registry.get("broken-test") is None
    assert (OnEvent.connect_list, OnEvent.disconnect_list, Scheduler.jobs) == baseline
    with pytest.raises(RuntimeError, match="重启"):
        runtime.load(remove_pages=unregister_component)

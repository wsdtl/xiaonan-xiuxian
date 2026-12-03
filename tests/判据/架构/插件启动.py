"""判据 架构｜从正式应用入口验证插件装配及平台静态资源归属。"""

import json
import os
import shutil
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
    "plugins/xiuxian/game/app.py",
    "plugins/xiuxian/game/cmd/command.py", "plugins/xiuxian/game/cmd/__init__.py",
    "plugins/xiuxian/game/web/router.py", "plugins/xiuxian/game/pages.py",
    "plugins/xiuxian/game/web/",
    "api/pages.py", "api/shell.py",
)
ROOT = Path(__file__).resolve().parents[3]

CHECK = r"""
import asyncio
import re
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
    body = b"".join(item.get("body", b"") for item in messages[1:])
    return start["status"], dict(start["headers"]), body

async def check():
    assert (await get("/"))[0] == 200
    assert (await get("/g/xiuxian/static/tool/info/index.html"))[0] == 404
    for asset in ("shell.css", "shell.js"):
        status, headers, _ = await get("/static/platform/" + asset)
        assert status == 200, (keys, asset)
        assert headers[b"cache-control"] == b"no-cache"
        assert (await get("/g/xiuxian/static/platform/" + asset))[0] == 404
    pages = {
        "assembly": "tool/zhuangpei", "baike": "tool/baike", "battle": "",
        "battle/demo": "battle-report",
        "butian": "tool/butian", "jiaoyi": "tool/jiaoyi", "lianzhen": "tool/lianzhen",
        "lingbao": "tool/lingbao", "tongquetai": "tool/tongquetai",
        "wanzhen": "tool/wanzhen", "world-map": "world-map", "info": "tool/info",
    }
    for prefix in ("", "/g/xiuxian"):
        for path, assets in pages.items():
            status, headers, body = await get(f"{prefix}/{path}")
            assert status == (200 if "xiuxian" in keys else 404)
            if status != 200:
                continue
            assert body.count(b'id="main"') == 1 and body.count(b"<!doctype html>") == 1
            assert headers[b"cache-control"] == b"no-store"
            assert b"frame-ancestors 'none'" in headers[b"content-security-policy"]
            for asset in ("theme.css", "ui.css", "shell.css", "theme.js", "shell.js"):
                assert f"/static/platform/{asset}".encode() in body, (path, asset)
            # 页面引用的插件资源（模块、样式、脚本）必须都能取到。
            for url in sorted(set(re.findall(rb'(/g/xiuxian/static/[^"\']+)', body))):
                assert (await get(url.decode()))[0] == 200, (path, url)
            if not assets:
                continue
            module = f"/g/xiuxian/static/{assets}/app.js"
            assert f'data-module="{module}"'.encode() in body or module.encode() in body, path
    for prefix in ("", "/g/xiuxian"):
        for path in ("lingtian", "visibility"):
            assert (await get(f"{prefix}/{path}"))[0] == 404, (prefix, path)

asyncio.run(check())
"""


RELEASE_CHECK = r"""
import asyncio
from pathlib import Path

from launch.config import config

root = Path.cwd()
temporary = root / "_输出" / "临时"
assert config.base_dir == root
assert not config.get("QQ_BOT_APP_ID") and not config.get("QQ_BOT_SECRET")
config.custom.update(
    ASSIST_ROUTER_DB=str(temporary / "assist_router.db"),
    DATABASE_PATH=str(temporary / "game.db"),
    RUNTIME_LOG_DATABASE_PATH=str(temporary / "runtime_log.db"),
    PLUGINS_ENABLED='["xiuxian","status"]',
)

from assist_router import service
from launch.adapter import dispatch_local_message
from launch.adapter.qq_protocol.render import render_qq_message
from main import create_app
from message import render_local_message

app = create_app()
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.paths import reset_current

reset_current()


async def reply(command):
    result = await dispatch_local_message(game_user_id="deploy-check", raw_message=command)
    assert result.matched and len(result.replies) == 1, command
    return result.replies[0].message


async def check():
    async with app.router.lifespan_context(app):
        assert service.started
        assert (temporary / "assist_router.db").is_file()
        assert (root / "launch" / "runtime" / "server.lock").is_file()
        services = current_game_services()
        assert services.core.database.path == temporary / "game.db"
        assert (temporary / "runtime_log.db").is_file()
        config.custom["DEFAULT_PLUGIN"] = "status"
        assert render_qq_message(await reply("status"))["kind"] == "text"
        config.custom["DEFAULT_PLUGIN"] = "xiuxian"
        message = await reply("帮助")
        local = render_local_message(message)
        qq = render_qq_message(message)
        assert local.kind == "markdown"
        assert local.content == qq["markdown"]["content"]
        assert [action.data for action in local.actions] == [
            button["action"]["data"]
            for row in qq["keyboard"]["content"]["rows"]
            for button in row["buttons"]
        ]
        assert local.actions
        assert not (root / "database").exists()
        assert not (root / "plugins" / "xiuxian" / "database").exists()
    assert not service.started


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


@pytest.mark.parametrize("copied", (None, "内容被截断"))
def test_release_rejects_missing_or_changed_packaged_template(monkeypatch, tmp_path, copied):
    import build

    template = Path("plugins/xiuxian/templates/人物.md")
    source = tmp_path / template
    source.parent.mkdir(parents=True)
    source.write_text("# 人物", encoding="utf-8")
    release = tmp_path / "BUILD"

    release.mkdir()
    previous = release / "构建信息.json"
    previous.write_text("旧发布包", encoding="utf-8")

    def copy_plugins(destination, name, with_docs):
        assert name == "plugins"
        if copied is None:
            return 0
        target = destination / template
        target.parent.mkdir(parents=True)
        target.write_text(copied, encoding="utf-8")
        return 1

    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setattr(build, "BUILD", release)
    monkeypatch.setattr(build, "BODY", ("plugins",))
    monkeypatch.setattr(build, "_copytree", copy_plugins)
    with pytest.raises(SystemExit, match=r"打包模板与源码不一致：.*人物\.md"):
        build.pack(with_tools=False, with_tests=False, with_docs=False)
    assert previous.read_text(encoding="utf-8") == "旧发布包"
    assert not (release / template).exists()


def test_release_restores_previous_package_when_promotion_fails(monkeypatch, tmp_path):
    import build

    release = tmp_path / "BUILD"
    release.mkdir()
    previous = release / "构建信息.json"
    previous.write_text("旧发布包", encoding="utf-8")
    monkeypatch.setattr(build, "BUILD", release)
    monkeypatch.setattr(build, "BODY", ())
    monkeypatch.setattr(build, "_assemble_package", lambda *args: {})
    rename = Path.rename

    def fail_promotion(path, target):
        if path.name == "package" and target == release:
            raise OSError("发布目录被占用")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", fail_promotion)
    with pytest.raises(OSError, match="发布目录被占用"):
        build.pack(with_tools=False, with_tests=False, with_docs=False)
    assert previous.read_text(encoding="utf-8") == "旧发布包"


def test_release_package_starts_in_an_isolated_directory(monkeypatch, tmp_path):
    import build

    release = tmp_path / "release"
    monkeypatch.setattr(build, "BUILD", release)
    info = build.pack(with_tools=False, with_tests=False, with_docs=False)
    retired = info["覆盖更新时移除的旧文件"]
    template_prefix = "plugins/xiuxian/templates/"
    retired_templates = {name for name in retired if name.startswith(template_prefix)}
    assert len(retired_templates) == 87
    assert {
        f"{template_prefix}{name}.md"
        for name in (
            "位置", "天道后台", "查看-命中", "演阵台-页面", "网页资源关闭-成功",
            "升阶-失败", "升阶-成功", "升阶方案-失败", "升阶方案-页面",
        )
    } <= retired_templates
    assert set(retired) - retired_templates == {
        "plugins/xiuxian/game/startup/active_recovery.py",
        "plugins/xiuxian/game/startup/daolv_use_ports.py",
        "plugins/xiuxian/game/startup/use_ports.py",
        "plugins/xiuxian/game/core/asset/ref.py",
        "plugins/xiuxian/game/features/_command_access.py",
        "plugins/xiuxian/game/features/_sect_access.py",
        "plugins/xiuxian/game/features/panel.py",
        "plugins/xiuxian/game/features/peiyang_failures.py",
        "plugins/xiuxian/game/features/presentation.py",
        "assist_router/templates/绑定-回执.md",
        "message/registry.py",
        "message/namespaces.py",
        "message/dispatch.py",
        "plugins/xiuxian/game/core/combat/presentation.py",
        "plugins/xiuxian/game/core/innate_treasure/presentation.py",
        "plugins/xiuxian/game/cmd/行动/roster.py",
        "api/middleware.py",
        "plugins/xiuxian/game/web/shell.py",
        "plugins/xiuxian/game/cmd/site.py",
        "plugins/xiuxian/game/cmd/修行/先天灵宝/site.py",
        "plugins/xiuxian/static/tool/lingbao/index.html",
        "plugins/xiuxian/game/cmd/宗门/万珍殿/site.py",
        "plugins/xiuxian/static/tool/wanzhen/index.html",
        "plugins/xiuxian/game/cmd/宗门/演阵台/site.py",
        "plugins/xiuxian/static/tool/lianzhen/index.html",
        "plugins/xiuxian/game/cmd/宗门/灵田/site.py",
        "plugins/xiuxian/static/tool/lingtian/index.html",
        "plugins/xiuxian/game/web/lingtian.py",
        "plugins/xiuxian/game/web/lingtian.html",
        "plugins/xiuxian/static/tool/lingtian/app.js",
        "plugins/xiuxian/game/web/visibility.html",
        "plugins/xiuxian/static/visibility/app.js",
        "plugins/xiuxian/game/cmd/特殊地点/裂天原/site.py",
        "plugins/xiuxian/static/tool/butian/index.html",
        "plugins/xiuxian/game/cmd/特殊地点/铜雀台/site.py",
        "plugins/xiuxian/static/tool/tongquetai/index.html",
        "plugins/xiuxian/game/cmd/查看与工具/查看/site.py",
        "plugins/xiuxian/static/tool/baike/index.html",
        "plugins/xiuxian/static/tool/info/index.html",
        "plugins/xiuxian/game/cmd/查看与工具/地图/site.py",
        "plugins/xiuxian/static/world-map/index.html",
        "plugins/xiuxian/game/cmd/战斗/战报/site.py",
        "plugins/xiuxian/static/battle-report/index.html",
        "plugins/xiuxian/static/page/visibility.html",
        "plugins/xiuxian/static/page/battle.html",
        "plugins/xiuxian/game/cmd/行动/交易/site.py",
        "plugins/xiuxian/game/cmd/查看与工具/装配台/site.py",
        "plugins/xiuxian/static/tool/jiaoyi/index.html",
        "plugins/xiuxian/static/tool/zhuangpei/index.html",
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
        "plugins/xiuxian/data/物品/规则/基础物品/升阶.json",
    }
    assert all(not (release / name).exists() for name in info["覆盖更新时移除的旧文件"])
    assert set(info["覆盖更新时移除的旧代码目录"]) == {
        "message/renderers", "message/templates", "plugins/xiuxian/legacy_display",
        "plugins/xiuxian/static/game-console", "static/game-console",
        "plugins/xiuxian/data/玩法/修行/升阶",
        "plugins/xiuxian/game/cmd/修行/升阶",
        "plugins/xiuxian/game/features/shengjie",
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
    _verify_release_resources(release)
    _check_release_lifespan(release, tmp_path / "install")


def _verify_release_resources(release: Path) -> None:
    from message import PluginTemplates

    for plugin in (release / "plugins").iterdir():
        if plugin.is_dir():
            PluginTemplates(plugin).validate_all()

    plugin = release / "plugins" / "xiuxian"
    active_images = {
        f"static/images/active/{name}.png"
        for name in ("闭关", "采药", "采矿", "探险", "切磋", "宗门战", "周本")
    }
    required = set(active_images)
    for path in (plugin / "data").rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        picture = data.get("图片") if isinstance(data, dict) else None
        if isinstance(picture, str) and picture.startswith("static/images/"):
            required.add(picture)
    missing = sorted(name for name in required if not (plugin / name).is_file())
    assert not missing, f"发布包缺少图片：{missing}"
    expected = bytes.fromhex("89504e470d0a1a0a0000000d494844520000010000000100")
    for name in sorted(active_images):
        with (plugin / name).open("rb") as image:
            assert image.read(len(expected)) == expected, name


def _check_release_lifespan(release: Path, install: Path) -> None:
    old_info = install / "plugins/xiuxian/static/tool/info/index.html"
    old_info.parent.mkdir(parents=True)
    old_info.write_text("<!doctype html><title>Legacy info</title>", encoding="utf-8")
    shutil.copytree(release, install, dirs_exist_ok=True)
    assert old_info.is_file()
    manifest = json.loads((release / "构建信息.json").read_text(encoding="utf-8"))
    for name in manifest["覆盖更新时移除的旧文件"]:
        (install / name).unlink(missing_ok=True)
    assert not old_info.exists()
    shutil.copy2(install / ".env.example", install / ".env")
    result = subprocess.run(
        [sys.executable, "-E", "-X", "utf8", "-c", RELEASE_CHECK],
        cwd=install,
        env={
            **os.environ,
            "GAME_TEST_MODE": "1",
            **dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(install.parent)),
        },
        capture_output=True,
        encoding="utf-8",
        timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr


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


def test_battle_theme_colors_exist_in_both_themes():
    """战报.json 只写主题色名；每个名字在深浅两套主题里都要有对应变量。"""

    import re

    theme = (ROOT / "static" / "platform" / "theme.css").read_text(encoding="utf-8")
    light_at = theme.index('[data-theme="light"]')
    blocks = (theme[:light_at], theme[light_at:])
    data = json.loads((ROOT / "plugins/xiuxian/data/战斗/展示/战报.json").read_text(encoding="utf-8-sig"))
    visual = data["视觉"]
    names = {*visual["参战者主题色"], visual["系统"]["主题色"]}
    names |= {value["主题色"] for value in visual["资源"].values()}
    names |= {value["主题色"] for value in data["标准化"]["分类"]}
    assert not re.search(r"#[0-9a-fA-F]{6}", json.dumps(visual))
    for name in sorted(names):
        for block in blocks:
            assert re.search(rf"--{re.escape(name)}\s*:", block), name


def test_page_text_keys_are_checked_at_startup():
    """网页文案键在页面模块导入时登记，启动校验对缺键直接报错。"""

    import pytest

    from message.md_templates import MarkdownTemplateError
    from plugins.xiuxian.game.web import responses

    class _Data:
        def dataset(self, name):
            return {"判据页": {"有": "一句话"}} if name == "判据页网页文案" else {}

    saved = dict(responses._PAGE_TEXTS)
    try:
        responses._PAGE_TEXTS.clear()
        responses.page_text("判据页", ("有",))
        responses.validate_page_texts(_Data())
        responses.page_text("判据页", ("没有",))
        with pytest.raises(MarkdownTemplateError, match="没有"):
            responses.validate_page_texts(_Data())
    finally:
        responses._PAGE_TEXTS.clear()
        responses._PAGE_TEXTS.update(saved)

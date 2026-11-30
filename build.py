"""把游戏本体与 data 打进 BUILD/，供「复制进去、替换」的更新方式。

用法（在仓库根）：

    .venv/Scripts/python.exe -X utf8 build.py              # 打包 ＋ 部署自检（默认）
    .venv/Scripts/python.exe -X utf8 build.py --跳过自检    # 只打包
    .venv/Scripts/python.exe -X utf8 build.py --含工具      # 连 tools/ 一起打（维护用）
    .venv/Scripts/python.exe -X utf8 build.py --含测试      # 连 tests/ 一起打
    .venv/Scripts/python.exe -X utf8 build.py --含说明      # 连 .md 说明一起打（默认不带）
    .venv/Scripts/python.exe -X utf8 build.py --压缩        # 额外产出 BUILD.zip

三条硬规矩：

1. **运行期目录不进包**：`database/`、`.runtime/`、`log/`、`certs/`、`.venv/`、`.env` 一律不拷；
   **包内的运行期状态也剔掉**（`launch/runtime/` 里的单实例锁 `server.lock`——它由 `launch/runtime_guard.py`
   启动时自建，跟着包走会去顶服务器上正被占用的锁，Windows 下复制会当场报文件占用）。
   这些目录（连同它们的旧内容）**替换时原样留在服务器上**，所以更新永远不会碰到存档；
   程序启动时自己判断它们在不在、缺了就建（`database/`、`log/`、`.runtime/` 都已自建）。
2. **产物边界**：打包只清空并重建 `BUILD/`；压缩模式另写根目录的 `BUILD.zip`，部署自检只在临时目录执行。
3. **打完自检**：把 BUILD 拷到临时目录，在独立进程进入实际应用生命周期。
   用隔离库验证平台身份与启用插件，派发本地命令，确认发布模板和启动守卫可用。
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent
BUILD = ROOT / "BUILD"
PLUGIN_ROOT = ROOT / "plugins" / "xiuxian"

#: 游戏本体：入口、启动脚本、依赖、运行时代码、辅助路由、平台入口与正式数据。
BODY = (
    "launch", "message", "assist_router", "api", "plugins", "static",
    "main.py", "requirements.txt", "start.bat", "start.sh", ".env.example",
)
#: 说明文档（含 `data/` 里各组件与各面的 `说明.md`）默认**不进包**：部署只要干净的代码与数据。
#: 加 `--含说明` 才带上它们，给需要留档的场合。
DOCS = (
    "README.md", "文档",
)
#: 按开关附加。
OPTIONAL = {"tools": "含工具", "tests": "含测试"}

#: 永不进包：运行期状态与私密配置。它们的旧内容在替换时原样保留。
KEEP_OUT = (
    "BUILD", "database", ".runtime", "log", "certs", ".venv", ".env",
    ".git", ".history", ".pytest_cache", "_输出", "__pycache__",
)


#: 落在包内、但属于运行期状态的路径（相对仓库根）：进包就会在替换时顶掉服务器上的那一份。
RUNTIME_STATE = ("launch/runtime",)

#: 运行期状态的文件后缀：包里出现任何一个都算打包出错。
RUNTIME_SUFFIXES = (".lock", ".db", ".db-wal", ".db-shm", ".bak")

# 覆盖更新时由部署人员核对并移除的旧文件。
RETIRED_FILES = (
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
    *(f"plugins/xiuxian/templates/{branch}.md" for branch in (
            "万珍殿 丹鼎阁-候选 丹鼎阁-失败 丹鼎阁-成丹 丹鼎阁-页面 "
            "丹鼎阁-预览 丹鼎阁 交谈 传位 位置 "
            "切磋 前往 加入宗门 升阶 升阶方案 "
            "去 取消托管 天道后台 夺元 宗门 "
            "宗门战 战报 探险 暂别 查看-命中 "
            "查看 求子-同意 求子-拒绝 求子 演阵台-候选 "
            "演阵台-失败 演阵台-成阵 演阵台-页面 演阵台-预览 演阵台 "
            "灵田 灵脉 炼丹-失败 炼丹-选品级 炼丹 "
            "炼丹目录-列表 炼丹目录-失败 炼丹目录-预览 炼丹目录 炼器-失败 "
            "炼器 炼器目录-列表 炼器目录-器律 炼器目录-失败 炼器目录-预览 "
            "炼器目录 炼阵-失败 炼阵-选品级 炼阵 炼阵目录-列表 "
            "炼阵目录-失败 炼阵目录-选品级 炼阵目录-预览 炼阵目录 生育 "
            "百炼堂-候选 百炼堂-失败 百炼堂-成器 百炼堂-页面 百炼堂-预览 "
            "百炼堂 离开宗门 结束探险 继续托管 网页资源公开-失败 "
            "网页资源公开-成功 网页资源关闭-失败 网页资源关闭-成功 藏经阁 血脉 "
            "补天 赠予 进入宗门 退出宗门 道侣 "
            "道侣存档 邀约 附近 "
    ).split()),
)

# 已整包退役的展示代码和静态资源。
RETIRED_DIRECTORIES = (
    "message/renderers",
    "message/templates",
    "plugins/xiuxian/legacy_display",
    "plugins/xiuxian/static/game-console",
    "static/game-console",
)


def _ignore(with_docs: bool):
    """往 BUILD 拷东西时跳过的：缓存、字节码、（默认还有）说明 md、以及包内运行期状态。"""

    blocked = [ROOT / part for part in RUNTIME_STATE]

    def _skip(directory: str, names: list[str]) -> set[str]:
        # copytree 是在**父目录**这一层问「哪些名字要跳过」，所以要看的是
        # 「当前目录 / 名字」是不是被挡的路径，而不是当前目录本身。
        current = pathlib.Path(directory).resolve()
        skipped = {name for name in names if name == "__pycache__"}
        relative = current.relative_to(ROOT).parts
        for name in names:
            child = (current / name).resolve()
            if (current / name).relative_to(ROOT).as_posix() in RETIRED_DIRECTORIES:
                retired_sources = any(
                    path.is_file() and path.suffix not in {".pyc", ".pyo"}
                    for path in child.rglob("*")
                )
                if retired_sources:
                    raise SystemExit(f"打包出错：已退役目录仍含源码或资源：{child}")
                skipped.add(name)
                continue
            if child in blocked:
                skipped.add(name)
            elif len(relative) == 2 and relative[0] == "plugins" and name == "database":
                # 组件存档不随代码包分发；部署时单独备份/迁移。
                skipped.add(name)
            elif name.endswith((".pyc", ".pyo")):
                skipped.add(name)
            elif (
                not with_docs
                and name.endswith(".md")
                and not (relative[:1] == ("plugins",) and relative[2:3] == ("templates",))
            ):
                skipped.add(name)
        return skipped

    return _skip


def _copytree(name: str, with_docs: bool = False) -> int:
    """拷一个顶层条目，返回file_count。

    跳过缓存与字节码。运行用 Markdown 模板随包发布，普通 Markdown 说明按开关附带。
    """

    source = ROOT / name
    target = BUILD / name
    if source.is_dir():
        shutil.copytree(
            source,
            target,
            dirs_exist_ok=True,
            ignore=_ignore(with_docs),
        )
        return sum(1 for path in target.rglob("*") if path.is_file())
    if not with_docs and source.suffix == ".md":
        return 0
    shutil.copy2(source, target)
    return 1


def _check_release_images() -> None:
    active_images = {
        f"static/images/active/{activity}.png"
        for activity in ("闭关", "采药", "采矿", "探险", "切磋", "宗门战")
    }
    required = set(active_images)
    for path in (PLUGIN_ROOT / "data").rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            picture = data.get("图片")
            if isinstance(picture, str) and picture.startswith("static/images/"):
                required.add(picture)

    missing = sorted(
        path for path in required if not (PLUGIN_ROOT / path).is_file()
    )
    if missing:
        examples = "、".join(missing[:5])
        raise SystemExit(
            f"打包缺少 {len(missing)} 张图片（例如 {examples}）。"
            "请从完整工作区复制 static/images 后重试。"
        )

    invalid = []
    expected_header = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" + (256).to_bytes(4, "big") * 2
    for path in sorted(active_images):
        with (PLUGIN_ROOT / path).open("rb") as image:
            if image.read(len(expected_header)) != expected_header:
                invalid.append(path)
    if invalid:
        raise SystemExit(
            "活动开场图必须为 256×256 PNG：" + "、".join(invalid)
        )


def _check_release_templates() -> tuple[pathlib.Path, ...]:
    from message import MarkdownTemplateError, PluginTemplates

    templates = []
    for plugin in sorted((ROOT / "plugins").glob("*")):
        if not plugin.is_dir():
            continue
        try:
            templates.extend(path.relative_to(ROOT) for path in PluginTemplates(plugin).validate_all())
        except MarkdownTemplateError as exc:
            raise SystemExit(f"打包模板校验失败 {exc}") from exc
    return tuple(templates)


def pack(with_tools: bool, with_tests: bool, with_docs: bool) -> dict:
    templates = _check_release_templates()
    _check_release_images()
    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(parents=True)
    file_count = 0
    missing: list[str] = []
    for name in BODY:
        if not (ROOT / name).exists():
            missing.append(name)
            continue
        file_count += _copytree(name, with_docs)
    if with_docs:
        for name in DOCS:
            if (ROOT / name).exists():
                file_count += _copytree(name, True)
    if with_tools:
        if (ROOT / "tools").exists():
            file_count += _copytree("tools", with_docs)
    if with_tests:
        if (ROOT / "tests").exists():
            file_count += _copytree("tests", with_docs)
    _validate_packed_files(templates)
    total_bytes = sum(path.stat().st_size for path in BUILD.rglob("*") if path.is_file())
    info = {
        "打包时间": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "来源提交": _commit(),
        "file_count": file_count,
        "总字节": total_bytes,
        "含工具": with_tools,
        "含测试": with_tests,
        "含说明": with_docs,
        "不进包（替换时原样保留）": list(KEEP_OUT[1:]),
        "覆盖更新时移除的旧文件": list(RETIRED_FILES),
        "覆盖更新时移除的旧代码目录": list(RETIRED_DIRECTORIES),
        "首次部署": [
            "把本目录内容复制到服务器上的安装目录",
            "把 .env.example 复制成 .env，按需改端口与密钥——这一步不能省，程序会明确报错要求它",
            "跑 start.bat（Windows）或 start.sh：它会自建 .venv、装依赖再启动",
        ],
        "日常更新": [
            "把新一份 BUILD 里的内容复制覆盖过去",
            "按本文件列出的旧文件和旧代码目录核对安装目录中的残留",
            "不要动服务器上的 .env、database/、log/、.runtime/、certs/——包里本来就没有它们",
        ],
        "包内说明": "运行用 Markdown 模板随包发布，普通说明由 --含说明 附带。",
    }
    (BUILD / "构建信息.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if missing:
        raise SystemExit(f"打包出错：仓库里找不到 {missing}")
    return info


def _validate_packed_files(templates: tuple[pathlib.Path, ...]) -> None:
    for path in templates:
        packaged = BUILD / path
        if not packaged.is_file() or packaged.read_bytes() != (ROOT / path).read_bytes():
            raise SystemExit(f"打包模板与源码不一致：{path.as_posix()}")
    # 安全断言：运行期目录一个都不许进包。
    leaked = [name for name in KEEP_OUT if (BUILD / name).exists()]
    if leaked:
        raise SystemExit(f"打包出错：运行期目录进了 BUILD：{leaked}")
    leaked_state = [part for part in RUNTIME_STATE if (BUILD / part).exists()]
    if leaked_state:
        raise SystemExit(f"打包出错：包内运行期状态进了 BUILD：{leaked_state}")
    dirty_files = [
        path.relative_to(BUILD).as_posix()
        for path in BUILD.rglob("*")
        if path.is_file() and path.name.endswith(RUNTIME_SUFFIXES)
    ]
    if dirty_files:
        raise SystemExit(f"打包出错：BUILD 里出现运行期文件（锁/库/备份）：{dirty_files[:5]}")
    for name in (
        "main.py",
        "plugins/xiuxian/game/app.py",
        "plugins/xiuxian/data/基础/读取规则.json",
        "static/platform/shell.css",
        "static/platform/shell.js",
    ):
        if not (BUILD / name).exists():
            raise SystemExit(f"打包出错：缺关键文件 {name}")
    retired = [name for name in (*RETIRED_FILES, *RETIRED_DIRECTORIES) if (BUILD / name).exists()]
    if retired:
        raise SystemExit(f"打包出错：已退役文件仍在发布包中：{retired}")
    _normalize_shell_scripts()
    for path in BUILD.rglob("*.sh"):
        if b"\r" in path.read_bytes():
            raise SystemExit(f"打包出错：{path.relative_to(BUILD)} 仍含 CR，Linux 下会跑不起来")


def _normalize_shell_scripts() -> int:
    """把包里的 `.sh` 钉成 LF。

    包内 shell 脚本使用 LF，避免行尾 CR 在 Linux 下被当作命令字符。
    """

    fixed = 0
    for path in BUILD.rglob("*.sh"):
        raw = path.read_bytes()
        if b"\r\n" in raw:
            path.write_bytes(raw.replace(b"\r\n", b"\n"))
            fixed += 1
    return fixed


def _commit() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10, check=False,
        )
        return result.stdout.strip() or "（未知）"
    except (OSError, subprocess.SubprocessError):
        return "（未知）"


def compress() -> pathlib.Path:
    archive = ROOT / "BUILD.zip"
    if archive.exists():
        archive.unlink()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(BUILD.rglob("*")):
            if path.is_file():
                bundle.write(path, path.relative_to(BUILD))
    return archive


SELF_CHECK_SCRIPT = """
import asyncio
import sys
from pathlib import Path

from launch.config import config

root = Path.cwd()
test_dir = root / "_输出" / "临时"
assert config.base_dir == root
assert not config.get("QQ_BOT_APP_ID") and not config.get("QQ_BOT_SECRET")
config.custom.update(
    ASSIST_ROUTER_DB=str(test_dir / "assist_router.db"),
    DATABASE_PATH=str(test_dir / "game.db"),
    RUNTIME_LOG_DATABASE_PATH=str(test_dir / "runtime_log.db"),
)

from launch.adapter import dispatch_local_message
from launch.plugins import enabled_plugins, plugin_for_message
from launch.adapter.qq_protocol.render import render_qq_message
from main import create_app
from message import render_local_message

plugins = enabled_plugins()
app = create_app()
assert ("plugins.xiuxian" in sys.modules) == ("xiuxian" in plugins)
assert ("plugins.status" in sys.modules) == ("status" in plugins)
if "xiuxian" in plugins:
    from plugins.xiuxian.game.app import current_game_services
    from plugins.xiuxian.game.paths import reset_current

    # 组件正式装配的路径受存档保护。测试启动通过游戏脚本配置使用隔离库。
    reset_current()

async def player_reply(command):
    result = await dispatch_local_message(game_user_id="deploy-check", raw_message=command)
    assert result.matched and len(result.replies) == 1, command
    (reply,) = result.replies
    local = render_local_message(reply.message)
    qq = render_qq_message(reply.message)
    assert local.content == qq["markdown"]["content"], command
    assert "{{" not in local.content, command
    assert [action.data for action in local.actions] == [
        button["action"]["data"]
        for row in qq.get("keyboard", {}).get("content", {}).get("rows", ())
        for button in row["buttons"]
    ], command
    return local

async def check():
    from assist_router import service

    async with app.router.lifespan_context(app):
        assert service.started
        assert (test_dir / "assist_router.db").is_file()
        assert (root / "launch" / "runtime" / "server.lock").is_file()
        assert (root / "log").is_dir()
        for file in ("shell.css", "shell.js", "console.css", "console.js"):
            assert (root / "static" / "platform" / file).is_file(), file
        binding = await dispatch_local_message(game_user_id="deploy-check", raw_message="bq")
        assert binding.matched and len(binding.replies) == 1
        assert render_qq_message(binding.replies[0].message) == {
            "kind": "text", "content": "仅主人可用。",
        }
        if "status" in plugins:
            previous = config.custom.get("DEFAULT_PLUGIN")
            config.custom["DEFAULT_PLUGIN"] = "status"
            try:
                status = await dispatch_local_message(game_user_id="deploy-check", raw_message="status")
            finally:
                if previous is None:
                    config.custom.pop("DEFAULT_PLUGIN", None)
                else:
                    config.custom["DEFAULT_PLUGIN"] = previous
            assert status.matched and len(status.replies) == 1
            message = status.replies[0].message
            heading, cpu, memory, disk = message.content.splitlines()
            assert heading == "服务器状态"
            assert cpu.startswith(("CPU: ", "CPU 核心: "))
            assert memory.startswith("内存: ") and disk.startswith("磁盘: ")
            assert render_qq_message(message) == {"kind": "text", "content": message.content}
        if "xiuxian" in plugins:
            services = current_game_services()
            assert services.core.database.path == test_dir / "game.db"
            assert (test_dir / "save-integrity.log").is_file()
            assert (test_dir / "runtime_log.db").is_file()
            assert app.url_path_for("plugin-static-xiuxian", path="images/") == "/g/xiuxian/static/images/"
            if plugin_for_message(private=True) == "xiuxian":
                result = await dispatch_local_message(game_user_id="deploy-check", raw_message="人物")
                assert result.matched and len(result.replies) == 1
                guard = result.replies[0].message
                assert "请先创建人物" in guard.content
                assert render_qq_message(guard)["markdown"]["content"] == guard.content

                help_result = await dispatch_local_message(
                    game_user_id="deploy-check", raw_message="帮助",
                )
                assert help_result.matched and len(help_result.replies) == 1
                reply = help_result.replies[0].message
                assert "# 分类" in reply.content.splitlines()
                assert "mqqapi://aio/inlinecmd?" in reply.content
                qq = render_qq_message(reply)
                assert qq["markdown"]["content"] == reply.content
                buttons = [
                    button
                    for row in qq["keyboard"]["content"]["rows"]
                    for button in row["buttons"]
                ]
                assert [button["id"] for button in buttons] == ["help-info"]
                assert buttons[0]["action"]["type"] == 0
                assert buttons[0]["action"]["data"] == reply.actions[0].data
                category = await dispatch_local_message(
                    game_user_id="deploy-check", raw_message="帮助 宗门",
                )
                assert category.matched and len(category.replies) == 1
                category_page = category.replies[0].message
                assert "宗门" in category_page.content
                from urllib.parse import quote

                detail_link = quote("帮助 命令 宗门", safe="")
                assert f"command={detail_link}&enter=false" in category_page.content
                detail = await dispatch_local_message(
                    game_user_id="deploy-check", raw_message="帮助 命令 宗门",
                )
                assert detail.matched and len(detail.replies) == 1
                detail_page = detail.replies[0].message
                assert "创建宗门须在地表" in detail_page.content
                assert render_qq_message(detail_page)["markdown"]["content"] == detail_page.content

                card = await dispatch_local_message(game_user_id="deploy-check", raw_message="查看 400106")
                assert card.matched and len(card.replies) == 1
                card_page = card.replies[0].message
                for marker in ("> 应对能力", "> 触发能力", "耗神12(8＋每目标2×2),冷却11回合", "观察角色:"):
                    assert marker in card_page.content, marker
                card_qq = render_qq_message(card_page)
                assert card_qq["markdown"]["content"] == card_page.content
                assert "{{" not in card_page.content
                card_buttons = [
                    button for row in card_qq["keyboard"]["content"]["rows"] for button in row["buttons"]
                ]
                assert [button["render_data"]["label"] for button in card_buttons] == ["打开百科", "纳戒", "帮助 查看"]
                assert [button["action"]["data"] for button in card_buttons] == [
                    action.data for action in card_page.actions
                ]
                assert card_buttons[0]["action"]["data"].endswith("/baike?q=400106")
                assert not await services.core.database.list_for_user("deploy-check")
                created = await player_reply("创建人物 部署校验 女 人族")
                assert "# 创建成功" in created.content
                assert await services.core.database.get_location("deploy-check") is not None

                overview = await player_reply("附近")
                assert "**山河**" in overview.content and "当前位置:" in overview.content
                back = next(action for action in overview.actions if action.data == "位置")
                assert back.behavior == "callback"
                position = await player_reply(back.data)
                assert "**所在之地**" in position.content
                assert "> 坐标:" in position.content and "海拔:" in position.content

                person = await player_reply("人物")
                race = services.features.zhongzu.find("人族")
                race_command = f"种族 {race.number}"
                race_link = quote(race_command, safe="")
                assert f"[人族](mqqapi://aio/inlinecmd?command={race_link}&enter=false" in person.content
                race_page = await player_reply(race_command)
                assert "寿元系数" in race_page.content

                owned = await player_reply("先天灵宝")
                assert "当前没有执掌先天灵宝" in owned.content
                assert "灵宝谱里还没有先天灵宝" in owned.content
                assert [action.data for action in owned.actions] == ["灵宝谱", "人物"]
                catalog = await player_reply(owned.actions[0].data)
                treasure = (await services.features.xiantian_lingbao.catalog(1)).owned[0]
                assert treasure.name in catalog.content
                assert any(action.data == f"查看 {treasure.treasure_id}" for action in catalog.actions)
        assert not (root / "database").exists()
        assert not (root / "plugins" / "xiuxian" / "database").exists()
    assert not service.started

asyncio.run(check())
print("自检通过：平台与启用插件按发布目录装配，测试库已隔离")
"""


def self_check() -> None:
    """从发布副本验证应用生命周期，使用独立测试库和空 QQ 凭据。"""
    temporary = ROOT / "_输出" / "临时"
    temporary.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="build-自检-", dir=temporary) as raw:
        deploy_dir = pathlib.Path(raw) / "install"
        shutil.copytree(BUILD, deploy_dir)
        shutil.copy2(deploy_dir / ".env.example", deploy_dir / ".env")
        result = subprocess.run(
            [sys.executable, "-E", "-X", "utf8", "-c", SELF_CHECK_SCRIPT],
            cwd=deploy_dir,
            env={
                **os.environ,
                "GAME_TEST_MODE": "1",
                "TEMP": str(temporary),
                "TMP": str(temporary),
                "TMPDIR": str(temporary),
            },
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
        tail = (result.stdout or "").strip().splitlines()[-2:]
        print("  自检输出：" + " / ".join(tail))
        if result.returncode != 0:
            print((result.stderr or "").strip()[-2000:])
            raise SystemExit("自检失败：发布副本无法完成应用装配")


def main() -> int:
    parser = argparse.ArgumentParser(description="打包游戏本体与 data 到 BUILD/")
    parser.add_argument("--含工具", dest="with_tools", action="store_true", help="连 tools/ 一起打包")
    parser.add_argument("--含测试", dest="with_tests", action="store_true", help="连 tests/ 一起打包")
    parser.add_argument("--含说明", dest="with_docs", action="store_true", help="连 .md 说明一起打包（默认不带）")
    parser.add_argument("--压缩", dest="compress", action="store_true", help="额外产出 BUILD.zip")
    parser.add_argument("--跳过自检", dest="skip_self_check", action="store_true", help="打完不跑部署自检")
    options = parser.parse_args()

    print("打包到 " + str(BUILD))
    info = pack(options.with_tools, options.with_tests, options.with_docs)
    print("  文件 " + str(info["file_count"]) + " 个，合计 " + f"{info['总字节'] / 1048576:.1f} MB" + "，来源提交 " + str(info["来源提交"]))
    print("  不进包（替换时原样保留）：" + "、".join(info["不进包（替换时原样保留）"]))
    if not options.with_docs:
        print("  说明 md 未打包（要带就加 --含说明）")
    if not options.skip_self_check:
        self_check()
    if options.compress:
        print("  压缩包：" + str(compress()))
    print("完成。把 BUILD 里的内容复制过去替换即可；database/、log/、.runtime/ 会留在原处。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

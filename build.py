"""把游戏本体与 data 打进 BUILD/，供「复制进去、替换」的更新方式。

用法（在仓库根）：

    .venv/Scripts/python.exe -X utf8 build.py              # 只打包
    .venv/Scripts/python.exe -X utf8 build.py --含工具      # 连 tools/ 一起打（维护用）
    .venv/Scripts/python.exe -X utf8 build.py --含测试      # 连 tests/ 一起打
    .venv/Scripts/python.exe -X utf8 build.py --含说明      # 连 .md 说明一起打（默认不带）
    .venv/Scripts/python.exe -X utf8 build.py --压缩        # 额外产出 BUILD.zip

打包范围：

1. **运行期目录不进包**：`database/`、`.runtime/`、`log/`、`certs/`、`.venv/`、`.env` 一律不拷；
   **包内的运行期状态也剔掉**（`launch/runtime/` 里的单实例锁 `server.lock`——它由 `launch/runtime_guard.py`
   启动时自建，跟着包走会去顶服务器上正被占用的锁，Windows 下复制会当场报文件占用）。
   这些目录（连同它们的旧内容）**替换时原样留在服务器上**，所以更新永远不会碰到存档；
   程序启动时自己判断它们在不在、缺了就建（`database/`、`log/`、`.runtime/` 都已自建）。
2. **产物边界**：在同级临时目录组包，通过复制检查后替换 `BUILD/`。压缩模式完成写入后替换 `BUILD.zip`。
"""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import shutil
import subprocess
import tempfile
import time
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent
BUILD = ROOT / "BUILD"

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
    *(f"plugins/xiuxian/templates/{branch}.md" for branch in (
            "万珍殿 丹鼎阁-候选 丹鼎阁-失败 丹鼎阁-成丹 丹鼎阁-页面 "
            "丹鼎阁-预览 丹鼎阁 交谈 传位 位置 "
            "切磋 前往 加入宗门 升阶 升阶方案 "
            "升阶-失败 升阶-成功 升阶方案-失败 升阶方案-页面 "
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

# 已整目录退役的代码、数据和静态资源。
RETIRED_DIRECTORIES = (
    "message/renderers",
    "message/templates",
    "plugins/xiuxian/legacy_display",
    "plugins/xiuxian/static/game-console",
    "static/game-console",
    "plugins/xiuxian/data/玩法/修行/升阶",
    "plugins/xiuxian/game/cmd/修行/升阶",
    "plugins/xiuxian/game/features/shengjie",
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


def _copytree(destination: pathlib.Path, name: str, with_docs: bool = False) -> int:
    """拷一个顶层条目，返回file_count。

    跳过缓存与字节码。运行用 Markdown 模板随包发布，普通 Markdown 说明按开关附带。
    """

    source = ROOT / name
    target = destination / name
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


def _template_files() -> tuple[pathlib.Path, ...]:
    return tuple(
        path.relative_to(ROOT)
        for path in sorted((ROOT / "plugins").glob("*/templates/**/*.md"))
        if path.is_file()
    )


def _rename_package(source: pathlib.Path, target: pathlib.Path) -> None:
    """给 Windows 上短暂占用发布文件的扫描进程留出释放时间。"""

    try:
        source.rename(target)
    except PermissionError as error:
        if getattr(error, "winerror", None) not in {5, 32}:
            raise
        time.sleep(0.5)
        source.rename(target)


def pack(with_tools: bool, with_tests: bool, with_docs: bool) -> dict:
    missing = [name for name in BODY if not (ROOT / name).exists()]
    if missing:
        raise SystemExit(f"打包出错：仓库里找不到 {missing}")
    templates = _template_files()
    BUILD.parent.mkdir(parents=True, exist_ok=True)
    workspace = pathlib.Path(tempfile.mkdtemp(prefix=".build-", dir=BUILD.parent))
    candidate = workspace / "package"
    previous = workspace / "previous"
    try:
        candidate.mkdir()
        info = _assemble_package(candidate, templates, with_tools, with_tests, with_docs)
        if BUILD.exists():
            _rename_package(BUILD, previous)
        try:
            _rename_package(candidate, BUILD)
        except OSError:
            if previous.exists():
                _rename_package(previous, BUILD)
            raise
    except BaseException:
        if previous.exists():
            print(f"旧发布包保留在 {previous}")
        else:
            shutil.rmtree(workspace)
        raise
    shutil.rmtree(workspace)
    return info


def _assemble_package(
    destination: pathlib.Path,
    templates: tuple[pathlib.Path, ...],
    with_tools: bool,
    with_tests: bool,
    with_docs: bool,
) -> dict:
    file_count = 0
    for name in BODY:
        file_count += _copytree(destination, name, with_docs)
    if with_docs:
        for name in DOCS:
            if (ROOT / name).exists():
                file_count += _copytree(destination, name, True)
    if with_tools:
        if (ROOT / "tools").exists():
            file_count += _copytree(destination, "tools", with_docs)
    if with_tests:
        if (ROOT / "tests").exists():
            file_count += _copytree(destination, "tests", with_docs)
    _validate_packed_files(destination, templates)
    total_bytes = sum(path.stat().st_size for path in destination.rglob("*") if path.is_file())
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
    (destination / "构建信息.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return info


def _validate_packed_files(destination: pathlib.Path, templates: tuple[pathlib.Path, ...]) -> None:
    for path in templates:
        packaged = destination / path
        if not packaged.is_file() or packaged.read_bytes() != (ROOT / path).read_bytes():
            raise SystemExit(f"打包模板与源码不一致：{path.as_posix()}")
    # 安全断言：运行期目录一个都不许进包。
    leaked = [name for name in KEEP_OUT if (destination / name).exists()]
    if leaked:
        raise SystemExit(f"打包出错：运行期目录进了 BUILD：{leaked}")
    leaked_state = [part for part in RUNTIME_STATE if (destination / part).exists()]
    if leaked_state:
        raise SystemExit(f"打包出错：包内运行期状态进了 BUILD：{leaked_state}")
    dirty_files = [
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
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
        if not (destination / name).exists():
            raise SystemExit(f"打包出错：缺关键文件 {name}")
    retired = [name for name in (*RETIRED_FILES, *RETIRED_DIRECTORIES) if (destination / name).exists()]
    if retired:
        raise SystemExit(f"打包出错：已退役文件仍在发布包中：{retired}")
    _normalize_shell_scripts(destination)
    for path in destination.rglob("*.sh"):
        if b"\r" in path.read_bytes():
            raise SystemExit(f"打包出错：{path.relative_to(destination)} 仍含 CR，Linux 下会跑不起来")


def _normalize_shell_scripts(destination: pathlib.Path) -> int:
    """把包里的 `.sh` 钉成 LF。

    包内 shell 脚本使用 LF，避免行尾 CR 在 Linux 下被当作命令字符。
    """

    fixed = 0
    for path in destination.rglob("*.sh"):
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
    with tempfile.TemporaryDirectory(prefix=".build-zip-", dir=archive.parent) as raw:
        candidate = pathlib.Path(raw) / archive.name
        with zipfile.ZipFile(candidate, "w", zipfile.ZIP_DEFLATED) as bundle:
            for path in sorted(BUILD.rglob("*")):
                if path.is_file():
                    bundle.write(path, path.relative_to(BUILD))
        candidate.replace(archive)
    return archive


def main() -> int:
    parser = argparse.ArgumentParser(description="打包游戏本体与 data 到 BUILD/")
    parser.add_argument("--含工具", dest="with_tools", action="store_true", help="连 tools/ 一起打包")
    parser.add_argument("--含测试", dest="with_tests", action="store_true", help="连 tests/ 一起打包")
    parser.add_argument("--含说明", dest="with_docs", action="store_true", help="连 .md 说明一起打包（默认不带）")
    parser.add_argument("--压缩", dest="compress", action="store_true", help="额外产出 BUILD.zip")
    options = parser.parse_args()

    print("打包到 " + str(BUILD))
    info = pack(options.with_tools, options.with_tests, options.with_docs)
    print("  文件 " + str(info["file_count"]) + " 个，合计 " + f"{info['总字节'] / 1048576:.1f} MB" + "，来源提交 " + str(info["来源提交"]))
    print("  不进包（替换时原样保留）：" + "、".join(info["不进包（替换时原样保留）"]))
    if not options.with_docs:
        print("  说明 md 未打包（要带就加 --含说明）")
    if options.compress:
        print("  压缩包：" + str(compress()))
    print("完成。把 BUILD 里的内容复制过去替换即可；database/、log/、.runtime/ 会留在原处。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

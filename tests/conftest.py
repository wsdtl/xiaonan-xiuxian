"""测试进程级隔离。

测试会通过 build_game_services() 装配真实服务链，而它的数据库路径来自 game.config。
不隔离的话：① 并行分片会同时写仓库里的 database/game.db，互相踩；
② 测试状态会落在真实存档上。所以每个 pytest 进程各用一份临时数据库。
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import replace
from pathlib import Path

import pytest

#: 进程启动时的标记，必须在任何判据模块导入前取；判据模块导入选择器不算授权。
_SCOPE_AT_START = os.environ.get("GAME_TEST_SCOPE")

from launch.paths import set_static_dir

_COMPONENT_ROOT = Path(__file__).resolve().parents[1] / "plugins" / "xiuxian"
# 静态目录必须先于 game.cmd 的模块级常量求值；根 static 退场后只认组件副本。
set_static_dir(_COMPONENT_ROOT / "static")

import plugins.xiuxian.game as game
from plugins.xiuxian.game import app
from plugins.xiuxian.game.core.data import JsonDataService
from launch.config import config
from launch.log import FILE_FORMAT, local_logger_id, logger

#: 测试临时目录统一落在系统临时目录下的专属子目录，不占项目目录、不污染仓库根。
#: 早先把 TEMP/TMP 指向项目内 `_输出/临时`，导致 pytest 的 `pytest-of-*` 会话目录
#: 越堆越多（几十万个复制出来的数据 JSON）却从不被清理——那正是「跑完不清理」的根因。
#: 改回系统临时目录后，由 pytest 自带的 `TempPathFactory` 在 session 结束时清理
#: （默认保留最近 `tmp_path_retention_count` 次、旧的改名 `garbage-*` 待下次回收），
#: 系统也会定期清 `%TEMP%`，不再堆积。
_TEMP_ROOT = Path(tempfile.gettempdir()) / "晓楠修仙-测试临时"
_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
os.environ.update(
    TEMP=str(_TEMP_ROOT),
    TMP=str(_TEMP_ROOT),
    TMPDIR=str(_TEMP_ROOT),
    # 测试必须显式标记：指向正式库时组合根会直接拒绝启动。
    GAME_TEST_MODE="1",
)


def _redirect_file_logs() -> None:
    """把 pytest 的文件日志挪到 _输出，别污染线上 runserver.log。"""

    root = Path(__file__).resolve().parents[1] / "_输出" / "测试日志"
    root.mkdir(parents=True, exist_ok=True)
    try:
        logger.remove(local_logger_id)
    except ValueError:
        pass
    logger.add(
        root / f"runserver-{os .getpid ()}.log",
        level=config.log.level,
        format=FILE_FORMAT,
        encoding="utf-8",
        colorize=False,
        backtrace=True,
        diagnose=False,
        enqueue=True,
    )


_redirect_file_logs()

_SCOPE_FILE_LIMIT = 15


def pytest_collection_modifyitems(config, items) -> None:
    """单次超过 15 个判据文件时必须走变更选择。

    全量不是顺手动作：先用 `tests/运行器/主程序.py` 按变更选；确需全量时
    在命令行显式设置 GAME_TEST_SCOPE=all，让这次全量留在执行记录里。
    运行器分片时自己设置 GAME_TEST_SCOPE=selected。
    """

    if _SCOPE_AT_START in {"selected", "all"}:
        return
    files = {str(item.path) for item in items if getattr(item, "path", None)}
    if len(files) > _SCOPE_FILE_LIMIT:
        raise pytest.UsageError(
            f"本次收集 {len(files)} 个判据文件，超过上限 {_SCOPE_FILE_LIMIT}。"
            "先用 tests/运行器/主程序.py 按变更选择；确需全量时显式设 GAME_TEST_SCOPE=all。"
        )


def _temporary_config(original, root):
    return replace(
        original,
        database=replace(original.database, path=root / "game.db"),
        runtime_log=replace(original.runtime_log, path=root / "runtime_log.db"),
    )


@pytest.fixture(scope="session", autouse=True)
def _isolated_database(tmp_path_factory):
    """整个会话把游戏数据库指到本进程专属的临时目录。

    用 `tmp_path_factory` 而不是 `mkdtemp`：pytest 的 `tmp_path_factory` 根目录由
    `--basetemp` / `$TEMP` 决定，本仓库已统一指到系统临时目录（见文件头 `_TEMP_ROOT`），
    不再落项目 `_输出/临时`；pytest 的 `TempPathFactory` 会在会话结束时清理自己建的目录。
    """

    root = tmp_path_factory.mktemp("game-db")
    original = game.config.game_config
    isolated = _temporary_config(original, root)
    # 两处引用都要换：组合根用 app 自己的名字，路径函数按需从 game.config 读。
    # 只改一处时，战报/展示流水仍会写进真实的 database/runtime_log.db。
    game.config.game_config = isolated
    app.game_config = isolated
    from plugins.xiuxian.game.config import is_protected_save

    assert not is_protected_save(isolated.database.path)
    assert not is_protected_save(isolated.runtime_log.path)
    yield
    game.config.game_config = original
    app.game_config = original


@pytest.fixture(autouse=True)
def _component_static():
    """组件装载会改全局 static；逐例恢复到组件副本，避免用例相互污染。"""

    set_static_dir(_COMPONENT_ROOT / "static")
    yield
    set_static_dir(_COMPONENT_ROOT / "static")


@pytest.fixture
def services(data_service, monkeypatch, tmp_path):
    """业务服务和数据库逐例隔离；正式 JSON 在进程内共享只读快照。"""

    isolated = _temporary_config(game.config.game_config, tmp_path / "services")
    monkeypatch.setattr(game.config, "game_config", isolated)
    monkeypatch.setattr(app, "game_config", isolated)

    class SnapshotDataService(JsonDataService):
        def initialize(self):
            if self.root != data_service.root:
                return super().initialize()
            if self._loaded is not None:
                raise RuntimeError("正式 JSON 已加载；数据更新必须重启服务")
            self._loaded = data_service._require_loaded()
            return self.status()

    # 仅本次夹具装配替换构造器；直接装载测试和重启测试仍走真实初始化。
    with monkeypatch.context() as assembly:
        assembly.setattr(app, "JsonDataService", SnapshotDataService)
        value = app.build_game_services(data_dir=_COMPONENT_ROOT / "data")
    try:
        yield value
    finally:
        value.core.database.close()


@pytest.fixture(scope="session")
def data_service() -> JsonDataService:
    """正式 JSON 的只读快照；判据共用，不碰数据库。"""

    service = JsonDataService(_COMPONENT_ROOT / "data")
    service.initialize()
    return service

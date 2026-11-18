"""测试进程级隔离。

测试会通过 build_game_services() 装配真实服务链，而它的数据库路径来自 game.config。
不隔离的话：① 并行分片会同时写仓库里的 database/game.db，互相踩；
② 测试状态会落在真实存档上。所以每个 pytest 进程各用一份临时数据库。
"""

from __future__ import annotations

import os
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

import game.config
from game import app
from game.core.combat import expand_build_section
from game.core.data import JsonDataService
from launch.config import config
from launch.log import FILE_FORMAT, local_logger_id, logger

_TEMP_ROOT = Path(__file__).resolve().parents[1] / "_输出" / "临时"
_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
os.environ.update(
    TEMP=str(_TEMP_ROOT),
    TMP=str(_TEMP_ROOT),
    TMPDIR=str(_TEMP_ROOT),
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


@pytest.fixture(scope="session", autouse=True)
def _isolated_database(tmp_path_factory):
    """整个会话把游戏数据库指到本进程专属的临时目录。

    用 `tmp_path_factory` 而不是 `mkdtemp`：本环境的 TEMP/TMP 没设，`mkdtemp`
    会回落到当前工作目录，把临时库落在仓库根；pytest 自己会在会话结束时收掉。
    """

    root = tmp_path_factory.mktemp("game-db")
    original = game.config.game_config
    isolated = replace(
        original,
        database=replace(original.database, path=root / "game.db"),
        runtime_log=replace(original.runtime_log, path=root / "runtime_log.db"),
    )
    # 两处引用都要换：组合根用 app 自己的名字，路径函数按需从 game.config 读。
    # 只改一处时，战报/事务回执仍会写进真实的 database/runtime_log.db。
    game.config.game_config = isolated
    app.game_config = isolated
    yield
    game.config.game_config = original
    app.game_config = original


@pytest.fixture
def services(data_service, monkeypatch):
    """业务服务逐例新建；正式 JSON 在进程内完成一次校验后共享只读快照。"""

    class SnapshotDataService(JsonDataService):
        def initialize(self, expand=None):
            if self.root != data_service.root or expand is not expand_build_section:
                return super().initialize(expand=expand)
            if self._loaded is not None:
                raise RuntimeError("正式 JSON 已加载；数据更新必须重启服务")
            self._loaded = data_service._require_loaded()
            return self.status()

    # 仅本次夹具装配替换构造器；直接装载测试和重启测试仍走真实初始化。
    with monkeypatch.context() as assembly:
        assembly.setattr(app, "JsonDataService", SnapshotDataService)
        value = app.build_game_services()
    try:
        yield value
    finally:
        value.core.database.close()


@pytest.fixture(scope="session")
def data_service() -> JsonDataService:
    """正式 JSON 的只读快照；判据共用，不碰数据库。"""

    service = JsonDataService(Path(__file__).resolve().parents[1] / "data")
    service.initialize(expand=expand_build_section)
    return service


@pytest.fixture(scope="session")
def save_copy(tmp_path_factory):
    """把真实存档复制成只读快照；判据只读副本，不碰 database/。"""

    source = Path(__file__).resolve().parents[1] / "database" / "game.db"
    if not source.is_file():
        pytest.skip(f"没有存档快照：{source }")
    target = tmp_path_factory.mktemp("save-copy") / "game.db"
    shutil.copy2(source, target)
    return target

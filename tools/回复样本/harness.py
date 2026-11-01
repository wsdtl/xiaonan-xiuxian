import asyncio, os, pathlib, sqlite3, sys
from dataclasses import replace
ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = ROOT / "_输出" / "回复样本" / "测试库"
BASE.mkdir(parents=True, exist_ok=True)
os.environ["TEMP"] = os.environ["TMP"] = str(ROOT / "_输出" / "临时")
sys.path.insert(0, str(ROOT))

import game.app as app
import game.config as config_module
from game.features.chuangjian_renwu.contracts import CreateCharacterRequest
from launch.adapter.local import dispatch
from launch.adapter.local.handler import LocalEventHandler


def copy_db() -> pathlib.Path:
    dst = BASE / "game.db"
    if dst.exists():
        return dst
    src = sqlite3.connect("file:" + str(ROOT / "database" / "game.db") + "?mode=ro", uri=True)
    out = sqlite3.connect(dst)
    src.backup(out)
    out.close(); src.close()
    return dst


async def build(guards: bool = True):
    db = copy_db()
    log = BASE / "runtime_log.db"
    for p in (log, pathlib.Path(str(log) + "-wal"), pathlib.Path(str(log) + "-shm")):
        p.unlink(missing_ok=True)
    app.game_config = replace(
        app.game_config,
        database=replace(app.game_config.database, path=db),
        runtime_log=replace(app.game_config.runtime_log, path=log),
    )
    config_module.game_config = app.game_config
    services = app.build_game_services()
    app._services = services
    from main import create_app
    create_app()
    if guards:
        from game.cmd.access_guard import register_game_access_guard

        register_game_access_guard()
    LocalEventHandler._build_command_index()
    return services


async def ensure_character(services, uid: str, name: str, gender: str = "男") -> None:
    try:
        await services.core.character.profile(uid)
        return
    except Exception:
        pass
    await services.features.chuangjian_renwu.create(
        CreateCharacterRequest(uid, "返工创建:" + uid, name, gender)
    )


async def run(uid: str, raw: str):
    return await dispatch(
        user_id=uid,
        raw_message=raw,
        event_id="返工:" + uid + ":" + __import__("uuid").uuid4().hex,
    )

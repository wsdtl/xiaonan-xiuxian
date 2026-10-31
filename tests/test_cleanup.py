"""清理规则测试：全库 TTL、活动记录裁剪、测试隔离。"""
from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _cleanup_module():
    path = ROOT / "tools" / "维护" / "数据清理.py"
    spec = importlib.util.spec_from_file_location("data_cleanup_for_tests", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _state_db(path: Path, rows: list[tuple[str, dict]]) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "CREATE TABLE player_state ("
            " user_id TEXT PRIMARY KEY, state_json TEXT NOT NULL,"
            " version INTEGER NOT NULL, updated_at TEXT NOT NULL"
            ")"
        )
        for user_id, state in rows:
            conn.execute(
                "INSERT INTO player_state (user_id, state_json, version, updated_at) VALUES (?, ?, 0, ?)",
                (user_id, json.dumps(state, ensure_ascii=False), "2026-01-01T00:00:00+00:00"),
            )
        conn.commit()
    finally:
        conn.close()


def test_global_receipt_prune_removes_expired_across_scopes(tmp_path, monkeypatch):
    from game.core.transaction_log import service

    path = tmp_path / "runtime_log.db"
    monkeypatch.setattr(service, "log_db_path", lambda: path)
    conn = service.log_connection()
    try:
        now = 1_800_000_000.0
        for scope, expired in (("a", True), ("a", False), ("b", True), ("b", False)):
            conn.execute(
                "INSERT INTO log_committed_transactions "
                "(transaction_id, user_id, request_id, business_type, changes_json, committed_at, expires_at, scope) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    f"{scope}-{expired}", "u", f"r-{scope}-{expired}", "测试", "{}",
                    "2026-01-01T00:00:00+00:00",
                    now - 1 if expired else now + 3600, scope,
                ),
            )
        conn.commit()
    finally:
        conn.close()

    removed = service.prune_expired(now=now, batch_size=1)
    assert removed == 2
    conn = service.log_connection()
    try:
        left = conn.execute("SELECT scope, expires_at FROM log_committed_transactions ORDER BY scope").fetchall()
    finally:
        conn.close()
    assert len(left) == 2
    assert {row[0] for row in left} == {"a", "b"}
    assert all(row[1] > now for row in left)


def test_activity_prune_keeps_latest_and_battles(tmp_path):
    cleanup = _cleanup_module()
    path = tmp_path / "game.db"
    state = {
        "retreat_latest/main": {"value": {"发起者": "u1", "闭关编号": "new"}},
        "retreat_session/new": {"value": {"开始时间": "2026-01-02"}},
        "retreat_settlement/new": {"value": {"完成轮数": 1}},
        "retreat_session/old": {"value": {"开始时间": "2026-01-01"}},
        "retreat_settlement/old": {"value": {"完成轮数": 1}},
        "exploration_latest/main": {"value": {"发起者": "u1", "探险编号": "exp-new"}},
        "exploration_session/exp-new": {"value": {"开始时间": "2026-01-02"}},
        "exploration_settlement/exp-new": {"value": {"完成场数": 1}},
        "exploration_battle/exp-new:01": {"value": {"场次": 1}},
        "exploration_battle/exp-new:02": {"value": {"场次": 2}},
        "exploration_session/exp-old": {"value": {"开始时间": "2026-01-01"}},
        "exploration_battle/exp-old:01": {"value": {"场次": 1}},
        "inventory/200001:01": {"value": {"数量": 1}},
    }
    _state_db(path, [("u1", state)])
    conn = sqlite3.connect(path)
    try:
        rows = [(str(uid), str(raw)) for uid, raw in conn.execute("SELECT user_id, state_json FROM player_state")]
        plans = cleanup.plan_activity_prune(rows, keep=1)
        assert len(plans) == 1
        deleted = set(plans[0]["delete"])
        assert deleted == {
            "retreat_session/old",
            "retreat_settlement/old",
            "exploration_session/exp-old",
            "exploration_battle/exp-old:01",
        }
        removed = cleanup.apply_activity_prune(conn, plans)
        assert removed == 4
        raw, version = conn.execute("SELECT state_json, version FROM player_state WHERE user_id = ?", ("u1",)).fetchone()
    finally:
        conn.close()
    remaining = json.loads(raw)
    assert version == 1
    assert "retreat_session/new" in remaining
    assert "exploration_battle/exp-new:02" in remaining
    assert "inventory/200001:01" in remaining
    assert "retreat_session/old" not in remaining


def test_another_players_latest_keeps_the_session(tmp_path):
    cleanup = _cleanup_module()
    path = tmp_path / "game.db"
    owner = {
        "retreat_latest/main": {"value": {"发起者": "u1", "闭关编号": "new"}},
        "retreat_session/new": {"value": {}},
        "retreat_session/old": {"value": {}},
    }
    participant = {
        "retreat_latest/main": {"value": {"发起者": "u1", "闭关编号": "old"}},
    }
    _state_db(path, [("u1", owner), ("u2", participant)])
    conn = sqlite3.connect(path)
    try:
        rows = [(str(uid), str(raw)) for uid, raw in conn.execute("SELECT user_id, state_json FROM player_state")]
        plans = cleanup.plan_activity_prune(rows, keep=1)
        assert all("retreat_session/old" not in plan["delete"] for plan in plans)
    finally:
        conn.close()


def test_runtime_log_path_is_temp_during_tests():
    from game.config import game_config
    from game.core.database.battle_report import runtime_log_database_path

    path = runtime_log_database_path()
    assert path == Path(game_config.runtime_log.path)
    assert path.parent != ROOT / "database"


def test_log_prune_keeps_only_current_scope(tmp_path):
    cleanup = _cleanup_module()
    path = tmp_path / "runtime_log.db"
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "CREATE TABLE log_committed_transactions ("
            "transaction_id TEXT PRIMARY KEY, user_id TEXT NOT NULL,"
            "request_id TEXT NOT NULL, business_type TEXT NOT NULL,"
            "changes_json TEXT NOT NULL, committed_at TEXT NOT NULL,"
            "expires_at REAL NOT NULL, scope TEXT NOT NULL DEFAULT '')"
        )
        now = 1_800_000_000.0
        for scope, expires in (("keep", now + 3600), ("old", now + 3600), ("old", now - 1)):
            conn.execute(
                "INSERT INTO log_committed_transactions VALUES (?, 'u', ?, '测试', '{}', 'now', ?, ?)",
                (scope + str(expires), str(expires), expires, scope),
            )
        conn.commit()
    finally:
        conn.close()
    stats = cleanup.prune_logs(
        path, cleanup.DEFAULT_RULES, apply=True, keep_scope="keep"
    )
    assert stats["旧作用域"] == 2
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute("SELECT scope FROM log_committed_transactions").fetchall()
    finally:
        conn.close()
    assert rows == [("keep",)]


def test_maintenance_feature_is_wired_and_runs(services):
    import asyncio

    report = asyncio.run(services.features.maintenance.run_due())
    assert report.receipts >= 0
    assert report.activity_keys >= 0


def test_maintenance_feature_prunes_activity_over_threshold(services):
    import asyncio

    from game.core.database import StateMutation, TransactionCommand

    user_id = "maintenance-over-threshold"
    operations = [
        StateMutation(user_id, "character", "main", {"姓名": "维护测试"}, 0),
        StateMutation(
            user_id,
            "retreat_latest",
            "main",
            {"发起者": user_id, "闭关编号": "keep"},
            0,
        ),
        StateMutation(user_id, "retreat_session", "keep", {"序号": 0}, 0),
    ]
    operations.extend(
        StateMutation(user_id, "retreat_session", f"old-{index}", {"序号": index}, 0)
        for index in range(205)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(user_id, "seed-maintenance", "测试", tuple(operations), {})
        )
    )
    report = asyncio.run(services.features.maintenance.run_due())
    assert report.activity_keys == 205
    remaining = {
        value.address.state_key
        for value in asyncio.run(services.core.database.list_for_user(user_id))
        if value.address.state_type == "retreat_session"
    }
    assert remaining == {"keep"}


def test_backup_default_excludes_runtime_log():
    path = ROOT / "tools" / "维护" / "存档备份.py"
    spec = importlib.util.spec_from_file_location("backup_for_tests", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    assert set(module._databases(False)) == {"game", "assist_router"}
    assert set(module._databases(True)) == {"game", "assist_router", "runtime_log"}

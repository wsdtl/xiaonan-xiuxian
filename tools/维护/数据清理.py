"""历史数据体检与清理：日志 TTL、旧活动状态、备份与验收现场。

默认 dry-run，只读；--apply 才写。写之前先备份 game.db + assist_router.db 到
.runtime/backups/清理-<时间戳>/；运行日志不备份（它是可丢弃的日志，不是资产）。

    .venv/Scripts/python.exe -X utf8 tools/维护/数据清理.py
    .venv/Scripts/python.exe -X utf8 tools/维护/数据清理.py --apply

**退出码：0 = 完成（dry-run 也返回 0）；1 = 有失败。**
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SCRATCH = ROOT / "_输出" / "临时"
SCRATCH.mkdir(parents=True, exist_ok=True)
# VACUUM 会写临时文件；本环境 %TEMP% 可能不可写，固定指到工作区。
os.environ["TEMP"] = os.environ["TMP"] = str(SCRATCH)
RULES_PATH = Path(__file__).with_name("清理规则.json")
OUTPUT = ROOT / "_输出"
RUNTIME_BACKUPS = ROOT / ".runtime" / "backups"
DB_DIR = ROOT / "database"

DEFAULT_RULES = {
    "日志": {
        "回执保留天": 7,
        "战报保留天": 7,
        "消息流水保留小时": 2,
        "删除批大小": 5000,
    },
    "存档": {"活动保留次数": 1},
    "备份": {
        "保留资产备份份数": 2,
        "保留旧备份份数": 1,
        "保留迁移备份天": 3,
        "验收产物保留小时": 24,
        "测试日志保留天": 7,
        "临时目录保留天": 1,
    },
    "告警": {
        "运行日志_MB": 200,
        "存档_MB": 30,
        "备份_MB": 300,
        "临时_MB": 200,
    },
}

ACTIVITY_TYPES = (
    "retreat_session",
    "retreat_settlement",
    "exploration_session",
    "exploration_settlement",
    "exploration_battle",
)
LATEST_POINTERS = (
    ("retreat_latest/main", "retreat", "闭关编号"),
    ("exploration_latest/main", "exploration", "探险编号"),
)


def _merge(base: dict, value: dict) -> dict:
    out = {key: (dict(item) if isinstance(item, dict) else item) for key, item in base.items()}
    for key, item in value.items():
        if isinstance(item, dict) and isinstance(out.get(key), dict):
            out[key].update(item)
        else:
            out[key] = item
    return out


def load_rules(path: Path = RULES_PATH) -> dict:
    if not path.is_file():
        return DEFAULT_RULES
    return _merge(DEFAULT_RULES, json.loads(path.read_text(encoding="utf-8")))


def human_bytes(value: float) -> str:
    size = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f}{unit}"
        size /= 1024
    return f"{size:.1f}GB"


def _size(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def _db_paths() -> dict[str, Path]:
    from assist_router.config import AssistRouterSettings
    from game.config import game_config

    return {
        "game": Path(game_config.database.path),
        "runtime_log": Path(game_config.runtime_log.path),
        "assist_router": Path(AssistRouterSettings().db_path),
    }


def _read_lock_pid() -> int | None:
    lock = ROOT / "launch" / "runtime" / "server.lock"
    try:
        raw = lock.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not raw.startswith("pid="):
        return None
    try:
        return int(raw.split("=", 1)[1])
    except ValueError:
        return None


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _require_no_live_instance() -> None:
    pid = _read_lock_pid()
    if _alive(pid):
        raise RuntimeError(f"检测到运行中的实例 pid={pid}，先停服再清理")


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


def scope_for_save(path: Path) -> str:
    """与 DatabaseService._receipt_scope 同式：存档库绝对路径 + ctime。"""

    try:
        stamp = int(path.stat().st_ctime)
    except OSError:
        stamp = 0
    return hashlib.sha1(f"{path.resolve()}|{stamp}".encode("utf-8")).hexdigest()[:16]


def expired_counts(path: Path, rules: dict) -> dict[str, int]:
    if not path.is_file():
        return {}
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=20)
    try:
        now = time.time()
        out: dict[str, int] = {}
        if _table_exists(conn, "log_committed_transactions"):
            out["回执"] = int(conn.execute(
                "SELECT COUNT(*) FROM log_committed_transactions WHERE expires_at <= ?", (now,)
            ).fetchone()[0])
        if _table_exists(conn, "log_battle_reports"):
            out["战报"] = int(conn.execute(
                "SELECT COUNT(*) FROM log_battle_reports WHERE expires_at <= ?", (now,)
            ).fetchone()[0])
        if _table_exists(conn, "log_message_flows"):
            out["消息"] = int(conn.execute(
                "SELECT COUNT(*) FROM log_message_flows WHERE expires_at <= ?", (now,)
            ).fetchone()[0])
        if _table_exists(conn, "log_birth_requests"):
            out["生育请求"] = int(conn.execute(
                "SELECT COUNT(*) FROM log_birth_requests WHERE expires_at <= ?", (now,)
            ).fetchone()[0])
        return out
    finally:
        conn.close()


def _delete_expired(conn: sqlite3.Connection, table: str, batch: int, now: float) -> int:
    removed = 0
    while True:
        cursor = conn.execute(
            f'DELETE FROM "{table}" WHERE rowid IN ('
            f' SELECT rowid FROM "{table}" WHERE expires_at <= ? LIMIT ?'
            ")",
            (now, batch),
        )
        conn.commit()
        done = int(cursor.rowcount or 0)
        removed += done
        if done < batch:
            return removed


def prune_logs(
    path: Path,
    rules: dict,
    *,
    apply: bool,
    keep_scope: str | None = None,
) -> dict[str, int]:
    """删日志库过期行与旧 scope；返回每类删除数。dry-run 只报数。"""

    if not path.is_file():
        return {}
    log_rules = rules["日志"]
    batch = int(log_rules["删除批大小"])
    now = time.time()
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=20) if not apply else sqlite3.connect(str(path), timeout=60)
    try:
        if not _table_exists(conn, "log_committed_transactions"):
            return {}
        if not apply:
            out = expired_counts(path, rules)
            if keep_scope:
                out["旧作用域"] = int(conn.execute(
                    "SELECT COUNT(*) FROM log_committed_transactions WHERE scope <> ?", (keep_scope,)
                ).fetchone()[0])
            return out
        removed: dict[str, int] = {}
        if keep_scope:
            cursor = conn.execute(
                "DELETE FROM log_committed_transactions WHERE scope <> ?", (keep_scope,)
            )
            conn.commit()
            removed["旧作用域"] = int(cursor.rowcount or 0)
        for table, key in (
            ("log_committed_transactions", "回执"),
            ("log_battle_reports", "战报"),
            ("log_message_flows", "消息"),
            ("log_birth_requests", "生育请求"),
        ):
            if _table_exists(conn, table):
                removed[key] = _delete_expired(conn, table, batch, now)
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.commit()
        return removed
    finally:
        conn.close()


def _latest_refs(rows: list[tuple[str, str]]) -> tuple[set[tuple[str, str, str]], set[tuple[str, str]]]:
    sessions: set[tuple[str, str, str]] = set()
    battles: set[tuple[str, str]] = set()
    for _uid, raw in rows:
        value = json.loads(raw)
        for pointer, kind, id_field in LATEST_POINTERS:
            entry = value.get(pointer)
            if not isinstance(entry, dict):
                continue
            payload = entry.get("value") if isinstance(entry.get("value"), dict) else entry
            owner = str(payload.get("发起者") or "")
            session_id = str(payload.get(id_field) or "")
            if not owner or not session_id:
                continue
            sessions.add((owner, f"{kind}_session", session_id))
            sessions.add((owner, f"{kind}_settlement", session_id))
            if kind == "exploration":
                battles.add((owner, session_id))
    return sessions, battles


def plan_activity_prune(rows: list[tuple[str, str]], *, keep: int = 1) -> list[dict]:
    """按 latest 指针保留活动记录；返回逐玩家删除计划（不写库）。"""

    if keep != 1:
        raise ValueError("当前只支持保留最新 1 次活动记录")
    sessions, battles = _latest_refs(rows)
    plans: list[dict] = []
    for uid, raw in rows:
        value = json.loads(raw)
        delete: list[str] = []
        for key in value:
            key = str(key)
            prefix, _, ident = key.partition("/")
            if prefix in ("retreat_session", "retreat_settlement", "exploration_session", "exploration_settlement"):
                if (uid, prefix, ident) not in sessions:
                    delete.append(key)
            elif prefix == "exploration_battle":
                session_id = ident.split(":", 1)[0]
                if (uid, session_id) not in battles:
                    delete.append(key)
        if delete:
            before = len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
            for key in delete:
                value.pop(key, None)
            after = len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
            plans.append(
                {
                    "user_id": uid,
                    "delete": tuple(delete),
                    "before_bytes": before,
                    "after_bytes": after,
                }
            )
    return plans


def apply_activity_prune(conn: sqlite3.Connection, plans: list[dict]) -> int:
    """按计划删除状态键；逐玩家一事务，行版本 +1。返回删除键数。"""

    now = datetime.now(timezone.utc).isoformat()
    removed = 0
    for plan in plans:
        uid = plan["user_id"]
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT state_json, version FROM player_state WHERE user_id = ?", (uid,)
            ).fetchone()
            if row is None:
                conn.rollback()
                continue
            value = json.loads(row[0])
            for key in plan["delete"]:
                value.pop(key, None)
            cursor = conn.execute(
                "UPDATE player_state SET state_json = ?, version = version + 1, updated_at = ? "
                "WHERE user_id = ? AND version = ?",
                (json.dumps(value, ensure_ascii=False, sort_keys=True), now, uid, int(row[1])),
            )
            if cursor.rowcount != 1:
                raise RuntimeError(f"清理时状态版本冲突：{uid}")
            conn.commit()
            removed += len(plan["delete"])
        except Exception:
            conn.rollback()
            raise
    return removed


def prune_activity(path: Path, rules: dict, *, apply: bool) -> dict[str, int]:
    if not path.is_file():
        return {}
    keep = int(rules["存档"]["活动保留次数"])
    conn = sqlite3.connect(str(path), timeout=60)
    try:
        rows = [(str(uid), str(raw)) for uid, raw in conn.execute(
            "SELECT user_id, state_json FROM player_state ORDER BY user_id"
        )]
        plans = plan_activity_prune(rows, keep=keep)
        removed = sum(len(plan["delete"]) for plan in plans)
        if not apply:
            return {"玩家": len(plans), "键": removed, "字节": sum(
                plan["before_bytes"] - plan["after_bytes"] for plan in plans
            )}
        deleted = apply_activity_prune(conn, plans)
        return {"玩家": len(plans), "键": deleted}
    finally:
        conn.close()


def _backup_assets(stamp: str) -> Path:
    target = RUNTIME_BACKUPS / f"清理前-{stamp}"
    target.mkdir(parents=True, exist_ok=False)
    receipt: dict[str, object] = {"时间": stamp, "数据库": {}}
    for name in ("game.db", "assist_router.db"):
        source = DB_DIR / name
        if not source.is_file():
            continue
        dest = target / name
        src = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)
        dst = sqlite3.connect(str(dest))
        try:
            src.backup(dst)
            integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            dst.close()
            src.close()
        if integrity != "ok":
            raise RuntimeError(f"{name} 备份完整性检查失败：{integrity}")
        digest = hashlib.sha256(dest.read_bytes()).hexdigest()
        receipt["数据库"][name] = {
            "字节": dest.stat().st_size,
            "sha256": digest,
            "完整性": integrity,
        }
    (target / "回执.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return target


def _force_writable(path: str) -> None:
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass


def _safe_remove(path: Path, roots: tuple[Path, ...]) -> int:
    resolved = path.resolve()
    if not any(resolved.is_relative_to(root.resolve()) for root in roots):
        raise RuntimeError(f"拒绝删除工作区外路径：{path}")
    if not path.exists():
        return 0
    size = _size(path)
    try:
        if path.is_dir():
            def _on_error(func, failed, _exc):
                _force_writable(failed)
                func(failed)

            shutil.rmtree(path, onerror=_on_error)
        else:
            _force_writable(str(path))
            path.unlink()
    except OSError:
        # 浏览器 profile 的扩展文件在 Windows 上会被 Python unlink 拒绝，
        # 但 cmd 的删除 API 可以；只在 _输出 内做这个兜底。
        if os.name != "nt":
            raise
        if path.is_dir():
            subprocess.run(
                ["cmd", "/c", "rd", "/s", "/q", str(path)],
                check=True, capture_output=True,
            )
        else:
            subprocess.run(
                ["cmd", "/c", "del", "/f", "/q", str(path)],
                check=True, capture_output=True,
            )
    return size


def prune_backups(rules: dict, *, apply: bool) -> dict[str, int]:
    backup_rules = rules["备份"]
    keep_assets = int(backup_rules["保留资产备份份数"])
    keep_old = int(backup_rules["保留旧备份份数"])
    removed = 0
    if RUNTIME_BACKUPS.is_dir():
        pre_dirs = sorted(
            [
                p for p in RUNTIME_BACKUPS.iterdir()
                if p.is_dir() and p.name.startswith("清理前-")
            ],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        asset_dirs = [
            p for p in RUNTIME_BACKUPS.iterdir()
            if p.is_dir() and (p.name.startswith("资产-") or p.name.startswith("清理-"))
            and not p.name.startswith("清理前-")
        ]
        legacy_dirs = [
            p for p in RUNTIME_BACKUPS.iterdir()
            if p.is_dir() and p.name.startswith("三库-")
        ]
        asset_dirs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        # 清理前快照至少留一份；这是回滚点，不被普通资产保留份数挤掉。
        drop = asset_dirs[keep_assets:] + pre_dirs[1:] + legacy_dirs
        for path in drop:
            if apply:
                removed += _safe_remove(path, (RUNTIME_BACKUPS,))
            else:
                removed += _size(path)
        old_game = sorted(
            [p for p in RUNTIME_BACKUPS.glob("game-before-*.db")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for path in old_game[keep_old:]:
            if apply:
                removed += _safe_remove(path, (RUNTIME_BACKUPS,))
            else:
                removed += _size(path)
        for orphan in list(RUNTIME_BACKUPS.glob("*.db-wal")) + list(RUNTIME_BACKUPS.glob("*.db-shm")):
            if apply:
                removed += _safe_remove(orphan, (RUNTIME_BACKUPS,))
            else:
                removed += _size(orphan)

    old_backup = OUTPUT / "备份"
    if old_backup.is_dir():
        items = sorted(old_backup.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in items[keep_old:]:
            if apply:
                removed += _safe_remove(path, (OUTPUT,))
            else:
                removed += _size(path)

    for name, days in (
        ("迁移备份", int(backup_rules["保留迁移备份天"])),
        ("迁移演练", int(backup_rules["保留迁移备份天"])),
    ):
        root = OUTPUT / name
        if not root.is_dir():
            continue
        cutoff = time.time() - days * 86400
        for path in list(root.iterdir()):
            if path.stat().st_mtime >= cutoff:
                continue
            if apply:
                removed += _safe_remove(path, (OUTPUT,))
            else:
                removed += _size(path)

    acceptance = OUTPUT / "验收"
    if acceptance.is_dir():
        cutoff = time.time() - int(backup_rules["验收产物保留小时"]) * 3600
        for path in list(acceptance.iterdir()):
            if path.stat().st_mtime >= cutoff:
                continue
            if apply:
                removed += _safe_remove(path, (OUTPUT,))
            else:
                removed += _size(path)

    test_logs = OUTPUT / "测试日志"
    if test_logs.is_dir():
        cutoff = time.time() - int(backup_rules["测试日志保留天"]) * 86400
        for path in list(test_logs.iterdir()):
            if path.stat().st_mtime >= cutoff:
                continue
            if apply:
                removed += _safe_remove(path, (OUTPUT,))
            else:
                removed += _size(path)

    scratch = OUTPUT / "临时"
    if scratch.is_dir():
        days = int(backup_rules["临时目录保留天"])
        cutoff = float("inf") if days <= 0 else time.time() - days * 86400
        for path in list(scratch.iterdir()):
            if path.stat().st_mtime >= cutoff:
                continue
            if apply:
                removed += _safe_remove(path, (OUTPUT,))
            else:
                removed += _size(path)

    preview = OUTPUT / "战报预览"
    if preview.is_dir():
        cutoff = time.time() - 7 * 86400
        for path in list(preview.iterdir()):
            if path.stat().st_mtime >= cutoff:
                continue
            if apply:
                removed += _safe_remove(path, (OUTPUT,))
            else:
                removed += _size(path)

    # _output 根下的一次性运行产物；脚本与 md 不动。
    cutoff = time.time() - 7 * 86400
    for pattern in ("*.db", "*.db-wal", "*.db-shm", "*.log"):
        for path in OUTPUT.glob(pattern):
            if path.is_file() and path.stat().st_mtime < cutoff:
                if apply:
                    removed += _safe_remove(path, (OUTPUT,))
                else:
                    removed += _size(path)
    return {"字节": removed}


def vacuum(path: Path) -> int:
    if not path.is_file():
        return 0
    before = path.stat().st_size
    conn = sqlite3.connect(str(path), timeout=60)
    try:
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("VACUUM")
        conn.execute("PRAGMA optimize")
        conn.commit()
    finally:
        conn.close()
    return before - path.stat().st_size


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="真正写入；默认 dry-run")
    parser.add_argument(
        "--only",
        choices=("all", "logs", "save", "backups"),
        default="all",
        help="只处理一类",
    )
    parser.add_argument("--no-vacuum", action="store_true", help="不 VACUUM")
    parser.add_argument("--rules", type=Path, default=RULES_PATH)
    args = parser.parse_args()

    rules = load_rules(args.rules)
    paths = _db_paths()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    print("== 数据清理 ==")
    print(f"  模式        {'APPLY' if args.apply else 'dry-run'}")
    print(f"  规则        {args.rules}")
    try:
        if args.apply:
            _require_no_live_instance()
        before = {name: _size(path) for name, path in paths.items()}
        for name, size in before.items():
            print(f"  {name:<12} {human_bytes(size)}")
        print("  运行日志过期", expired_counts(paths["runtime_log"], rules))
        if args.apply:
            backup = _backup_assets(stamp)
            print(f"  备份        {backup}")
        if args.only in ("all", "logs"):
            keep_scope = (
                scope_for_save(paths["game"])
                if rules["日志"].get("只保留当前scope", True)
                else None
            )
            print(
                "  日志清理    ",
                prune_logs(
                    paths["runtime_log"], rules, apply=args.apply, keep_scope=keep_scope
                ),
            )
        if args.only in ("all", "save"):
            print("  活动清理    ", prune_activity(paths["game"], rules, apply=args.apply))
        if args.only in ("all", "backups"):
            print("  现场清理    ", prune_backups(rules, apply=args.apply))
        if args.apply and not args.no_vacuum:
            for name in ("runtime_log", "game", "assist_router"):
                freed = vacuum(paths[name])
                print(f"  VACUUM {name:<12} {human_bytes(freed)}")
        after = {name: _size(path) for name, path in paths.items()}
        print("  清理后")
        for name, size in after.items():
            print(f"  {name:<12} {human_bytes(size)}  ({human_bytes(before[name] - size)} 回收)")
        return 0
    except Exception as error:  # noqa: BLE001 - 汇总为一行
        print(f"总账：失败 {type(error).__name__}: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""在临时库生成百万用户并测数据库容量，输出可比较的 JSON。"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
from random import Random
import sqlite3
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from plugins.xiuxian.game.core.database import StateAddress, StateMutation, TransactionCommand
from plugins.xiuxian.game.core.database.storage import SQLiteStateStore, _pack_json
from plugins.xiuxian.game.core.database.backup import backup_database
from plugins.xiuxian.game.core.save_integrity import SaveIntegrityService

STAMP = "2026-12-02T00:00:00+00:00"


def owner(index: int) -> str:
    return f"p{index:07d}"


def dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def seed(store: SQLiteStateStore, users: int) -> dict[str, int]:
    player = dump({key: {"value": value, "version": 1, "updated_at": STAMP} for key, value in (
        ("character/main", {"姓名": "基准", "资源": {"血气": 100, "精神": 100, "神魂": 100}}),
        ("player_state/main", {"行为": {"编号": "520001"}}),
        ("cultivation/main", {"功法": [None] * 6, "真意": [None] * 6}),
    )})
    weapon = dump({"编号": "710003", "等级": 1, "经验": 0, "器阶": "凡器", "器律": []})
    inventory = dump({"编号": "230001", "品级": "01", "数量": 100})
    card = dump({"编号": "400202", "品级": "01"})
    receipt = _pack_json(dump({"command": {}, "payload": {"奖励": 1}, "changes": []}))
    counts = {"players": users, "weapons": 0, "asset_rows": 0, "receipts": users}
    with closing(sqlite3.connect(store.path)) as db:
        for start in range(0, users, 5000):
            stop = min(start + 5000, users)
            ids = [(owner(i), i) for i in range(start, stop)]
            db.executemany("INSERT INTO player_state VALUES (?,?,1,?)", ((user, player, STAMP) for user, _ in ids))
            db.executemany("INSERT INTO player_location VALUES (?,?,?,1,?)", ((user, i % 200, i // 200 % 200, STAMP) for user, i in ids))
            db.executemany("INSERT INTO player_space VALUES (?,'地表','')", ((user,) for user, _ in ids))
            rows = []
            for user, i in ids:
                size = 10_000 if i == 0 else 10 if i % 100 == 0 else 1
                uid = f"weapon-{i:07x}-0000"
                rows.extend((
                    (user, "weapon_slot", "main", dump({"装备": uid})),
                    (user, "inventory", "01230001", inventory),
                    (user, "cultivation_library", "功法:400202:01", card),
                ))
                rows.extend((user, "weapon_instance", f"weapon-{i:07x}-{j:04x}", weapon) for j in range(size))
                counts["weapons"] += size
            db.executemany("INSERT INTO asset_state VALUES (?,?,?,?,1,?)",
                           ((*row, STAMP) for row in rows))
            counts["asset_rows"] += len(rows)
            db.executemany("INSERT INTO committed_requests VALUES (?,?,'seed','基准',?,?)",
                           ((user, user, receipt, STAMP) for user, _ in ids))
            db.commit()
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return counts


def stats(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    return {"p50": round(median(ordered), 3), **{
        f"p{p}": round(ordered[min(len(ordered)-1, (len(ordered)*p+99)//100-1)], 3)
        for p in (95, 99)
    }}


def measure(store: SQLiteStateStore, users: int, workers: int, requests: int) -> dict:
    def worker(worker_id: int):
        readings, writes, waits = [], [], []
        rng = Random(worker_id)
        for seq in range(requests):
            i = worker_id + workers * rng.randrange((users-worker_id-1)//workers + 1)
            user = owner(i)
            addresses = (StateAddress(user, "character", "main"),
                         StateAddress(user, "player_state", "main"),
                         StateAddress(user, "inventory", "01230001"),
                         StateAddress(user, "weapon_instance", f"weapon-{i:07x}-0000"))
            start = perf_counter()
            states = store.get_many(addresses)
            readings.append((perf_counter() - start)*1000)
            if seq % 2:
                continue
            # 读取后按不同版本交割角色结果、活动事实、库存与武器成长。
            mutations = tuple(StateMutation(user, state.address.state_type, state.address.state_key,
                                             {**state.value, "基准序号": seq}, state.version)
                              for state in states)
            start = perf_counter()
            store.commit(TransactionCommand(user, f"load-{workers}-{worker_id}-{seq}",
                                            "基准混合结算", mutations, {"采集编号": f"run-{worker_id}-{seq}"}),
                         observe_write_wait=lambda wait: waits.append(wait/1e6))
            writes.append((perf_counter() - start)*1000)
        return readings, writes, waits

    with ThreadPoolExecutor(workers) as executor, closing(sqlite3.connect(store.path)) as observer:
        observer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        started = perf_counter()
        results = list(executor.map(worker, range(workers)))
        elapsed = perf_counter() - started
        wal = store.path.with_name(store.path.name + "-wal")
        wal_size = wal.stat().st_size if wal.exists() else 0
    reads, writes, waits = [sum(group, []) for group in zip(*results)]
    return {"workers": workers, "reads": len(reads), "commits": len(writes),
            "read_ms": stats(reads), "commit_ms": stats(writes), "write_admission_ms": stats(waits),
            "commits_per_s": round(len(writes)/elapsed, 2), "wal_bytes_observed": wal_size}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--users", type=int, default=1_000_000)
    parser.add_argument("--requests", type=int, default=160)
    parser.add_argument("--workers", type=int, nargs="+", default=(1, 8, 32))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.users < max(args.workers) or min(args.workers) < 1 or args.requests < 1:
        parser.error("用户数必须覆盖工作线程，线程与请求必须为正数")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="database-capacity-", dir=args.output.parent.resolve()) as folder:
        base = Path(folder)
        store = SQLiteStateStore(base / "game.db")
        store.initialize()
        started = perf_counter()
        result = seed(store, args.users)
        result["seed_s"] = round(perf_counter() - started, 2)
        result["db_bytes"] = store.path.stat().st_size
        print("已生成容量库", result, flush=True)
        result["mixed_load"] = []
        for workers in args.workers:
            run = measure(store, args.users, workers, args.requests)
            result["mixed_load"].append(run)
            print(run, flush=True)
        page_times = []
        for _ in range(100):
            started = perf_counter()
            _, count, rows = store.weapon_inventory_page(owner(0), 0, 50, True, True)
            assert count == 10_000 and len(rows) == 50
            page_times.append((perf_counter() - started)*1000)
        result["heavy_weapon_page_ms"] = stats(page_times)
        started = perf_counter()
        after = ""
        scanned = peak_rows = 0
        tracemalloc.start()
        while True:
            cursor, rows = store.player_state_batch("player_state", "main", after, 512)
            if cursor is None:
                break
            scanned += len(rows)
            peak_rows = max(peak_rows, len(rows))
            after = cursor
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert scanned == args.users
        result["scan"] = {"seconds_with_tracing": round(perf_counter()-started, 2),
                          "peak_batch_rows": peak_rows, "python_peak_bytes": peak}
        print("分批扫描", result["scan"], flush=True)
        started = perf_counter()
        archive = backup_database(store.path, validate=SaveIntegrityService.accept_backup)
        assert archive is not None and archive.parent.name == "backups"
        result["backup_and_validation_s"] = round(perf_counter()-started, 2)
        started = perf_counter()
        with closing(sqlite3.connect(archive.as_uri()+"?mode=ro", uri=True)) as backup, closing(sqlite3.connect(base/"restored.db")) as restored:
            backup.backup(restored)
            assert restored.execute("PRAGMA quick_check").fetchone() == ("ok",)
            assert restored.execute("SELECT count(*) FROM player_state").fetchone()[0] == args.users
            assert restored.execute("SELECT count(*) FROM asset_state").fetchone()[0] == result["asset_rows"]
        result["restore_and_quick_check_s"] = round(perf_counter()-started, 2)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(result, flush=True)


if __name__ == "__main__":
    main()

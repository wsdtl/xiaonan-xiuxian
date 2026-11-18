"""按变更选判据并运行；无变更不跑，核心无覆盖失败关闭。

    python tests/运行器/主程序.py
    python tests/运行器/主程序.py --paths data/战斗/内容/功法/400001-...json
    python tests/运行器/主程序.py --list

选中 4 个以上判据时按本机 CPU 一半分片，每片独立 pytest 进程。
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import 变更选择

ROOT = pathlib.Path(__file__).resolve().parents[2]
PARALLEL_MIN_FILES = 4


def _print_selection(items: list[变更选择.Criterion]) -> None:
    for item in items:
        print(item.relative)


def _run_shard(paths: list[pathlib.Path]) -> tuple[int, str]:
    temporary = ROOT / "_输出" / "临时"
    temporary.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    environment.update(
        TEMP=str(temporary),
        TMP=str(temporary),
        TMPDIR=str(temporary),
    )
    done = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "-o",
            "addopts=",
            *[str(path) for path in paths],
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return int(done.returncode), (done.stdout or "") + (done.stderr or "")


def _shards(paths: list[pathlib.Path], count: int) -> list[list[pathlib.Path]]:
    buckets: list[list[pathlib.Path]] = [[] for _ in range(count)]
    totals = [0] * count
    for path in sorted(paths, key=lambda item: item.stat().st_size, reverse=True):
        index = min(range(count), key=totals.__getitem__)
        buckets[index].append(path)
        totals[index] += path.stat().st_size
    return [bucket for bucket in buckets if bucket]


def _run_selected(paths: list[pathlib.Path]) -> int:
    workers = max(1, (os.cpu_count() or 2) // 2)
    if len(paths) < PARALLEL_MIN_FILES or workers < 2:
        code, output = _run_shard(paths)
        print(output, end="")
        return code

    chunks = _shards(paths, min(workers, len(paths)))
    with ThreadPoolExecutor(max_workers=len(chunks)) as pool:
        futures = {pool.submit(_run_shard, chunk): index for index, chunk in enumerate(chunks, start=1)}
        results = []
        for future in as_completed(futures):
            code, output = future.result()
            results.append((code, output))
            print(f"--- 分片 {futures[future]}/{len(chunks)}，退出码 {code} ---", flush=True)
            print(output, end="", flush=True)
    return 0 if all(code == 0 for code, _ in results) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="按变更路径选择判据")
    parser.add_argument("--paths", nargs="*", default=None, help="显式变更路径")
    parser.add_argument("--list", action="store_true", help="只列出选中判据，不运行")
    args = parser.parse_args()

    criteria = 变更选择.load_criteria()
    if not criteria:
        print("没有找到任何判据：tests/判据/**/*.py")
        return 2

    changed = args.paths if args.paths is not None else 变更选择.changed_files()
    if not changed:
        print("工作区没有变更；未运行判据。")
        return 0
    selected = 变更选择.select_criteria(criteria, changed)
    uncovered = 变更选择.uncovered_paths(criteria, changed)

    manual = [path for path in 变更选择.review_paths(criteria, changed) if path not in uncovered]
    if manual:
        print("以下路径不设自动门禁，请按领域说明交叉核对：")
        for path in manual:
            print("  " + path)

    if uncovered:
        print("失败关闭：以下核心路径缺少实际执行的判据覆盖：")
        for path in uncovered:
            print("  " + path)
        return 2

    if not selected:
        print("没有选中判据；未运行。")
        return 0

    print(f"选中判据 {len (selected )} 个：", flush=True)
    _print_selection(selected)
    if args.list:
        return 0

    return _run_selected([item.path for item in selected])


if __name__ == "__main__":
    raise SystemExit(main())

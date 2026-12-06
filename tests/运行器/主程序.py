"""按变更选判据并运行；无变更不跑，核心无覆盖失败关闭。

    python tests/运行器/主程序.py
    python tests/运行器/主程序.py --list
    python tests/运行器/主程序.py --all --reason "阶段收口"

默认只跑工作区变更相关的判据；--all 才会跑全量，且必须写明原因。
选中 4 个以上判据时按本机 CPU 一半分片，每片独立 pytest 进程。
每片默认 180 秒硬超时，可用 XIAONAN_TEST_TIMEOUT_SECONDS 调整。
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed

import 变更选择

ROOT = pathlib.Path(__file__).resolve().parents[2]
PARALLEL_MIN_FILES = 4


def _print_selection(items: list[变更选择.Criterion]) -> None:
    for item in items:
        print(item.relative)


def _run_shard(paths: list[pathlib.Path]) -> tuple[int, str]:
    # 临时目录用系统临时路径，不落项目 `_输出/临时`：早先设成 `_输出/临时` 会把 pytest
    # 的 `pytest-of-*` 会话目录堆进项目（几十万个复制出来的数据 JSON）且从不清理。
    # 系统临时目录由 pytest 与系统按标准路径自清理。
    temporary = pathlib.Path(tempfile.gettempdir()) / "晓楠修仙-测试临时"
    temporary.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    environment.update(
        TEMP=str(temporary),
        TMP=str(temporary),
        TMPDIR=str(temporary),
    )
    timeout = max(1, int(os.environ.get("XIAONAN_TEST_TIMEOUT_SECONDS", "180")))
    try:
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
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return 124, f"分片超时：超过 {timeout} 秒，已终止。"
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
    parser.add_argument("--list", action="store_true", help="只列出选中判据，不运行")
    parser.add_argument("--all", action="store_true", help="显式全量；必须同时给出 --reason")
    parser.add_argument("--reason", default="", help="全量运行的收口原因")
    args = parser.parse_args()

    criteria = 变更选择.load_criteria()
    if not criteria:
        print("没有找到任何判据：tests/判据/**/*.py")
        return 2

    if args.all:
        if not args.reason.strip():
            print("拒绝全量：--all 必须同时给出 --reason。", file=sys.stderr)
            return 2
        print(f"全量模式：{args.reason.strip()}", flush=True)
        selected = criteria
        uncovered: list[str] = []
        manual: list[str] = []
    else:
        try:
            changed = 变更选择.changed_files()
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if not changed:
            print("工作区没有整改文件；未运行判据。")
            return 0
        # Windows 命令行习惯写反斜杠；选择器统一按仓库内的 "/" 路径匹配。
        changed = [path.replace("\\", "/") for path in changed]
        selected = 变更选择.select_criteria(criteria, changed)
        uncovered = 变更选择.uncovered_paths(criteria, changed)

        manual = [path for path in 变更选择.review_paths(criteria, changed) if path not in uncovered]
        if manual:
            print(f"普通路径 {len(manual)} 项不设自动门禁，请按领域说明交叉核对：")
            visible = manual if args.list else manual[:10]
            for path in visible:
                print("  " + path)
            if len(visible) < len(manual):
                print(f"  其余 {len(manual) - len(visible)} 项已省略；--list 显示完整路径。")

        if uncovered:
            print("失败关闭：以下核心路径缺少实际执行的判据覆盖：")
            for path in uncovered:
                print("  " + path)
            return 2

    if not selected:
        print("没有选中判据；未运行。")
        return 0

    print(f"选中判据 {len(selected)} 个：", flush=True)
    _print_selection(selected)
    if args.list:
        return 0

    return _run_selected([item.path for item in selected])


if __name__ == "__main__":
    raise SystemExit(main())

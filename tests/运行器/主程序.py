"""按变更选判据并运行；无变更不跑，无覆盖失败关闭。

    python tests/运行器/主程序.py
    python tests/运行器/主程序.py --paths data/战斗/内容/功法/400001-...json
    python tests/运行器/主程序.py --list
    python tests/运行器/主程序.py --all
"""
from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys

import 变更选择 as selector


def _print_selection(items: list[selector.Criterion]) -> None:
    for item in items:
        print(item.relative)


def main() -> int:
    parser = argparse.ArgumentParser(description="按变更路径选择判据")
    parser.add_argument("--paths", nargs="*", default=None, help="显式变更路径")
    parser.add_argument("--all", action="store_true", help="运行全部判据")
    parser.add_argument("--list", action="store_true", help="只列出选中判据，不运行")
    args = parser.parse_args()

    criteria = selector.load_criteria()
    if not criteria:
        print("没有找到任何判据：tests/判据/**/*.py")
        return 2

    if args.all:
        changed = sorted({item.relative for item in criteria})
        selected = criteria
        uncovered: list[str] = []
    else:
        changed = args.paths if args.paths is not None else selector.changed_files()
        if not changed:
            print("工作区没有变更；未运行判据。")
            return 0
        selected = selector.select_criteria(criteria, changed)
        uncovered = selector.uncovered_paths(criteria, changed)

    if uncovered:
        print("失败关闭：以下变更没有判据覆盖（补 COVERS 或新判据）：")
        for path in uncovered:
            print("  " + path)
        return 2

    if not selected:
        print("没有选中判据；未运行。")
        return 0

    print(f"选中判据 {len(selected)} 个：")
    _print_selection(selected)
    if args.list:
        return 0

    done = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-m",
            "pytest",
            "-q",
            *[str(item.path) for item in selected],
        ],
        cwd=pathlib.Path(__file__).resolve().parents[2],
    )
    return int(done.returncode)


if __name__ == "__main__":
    raise SystemExit(main())

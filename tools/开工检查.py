"""开工检查：把“读过哪些文档、基于哪个 HEAD、准备怎么验收”落盘。

用法：
    python tools/开工检查.py --task "任务" --accept "验收命令"
    python tools/开工检查.py --verify

默认写入 .runtime/preflight.json；该文件已被 .gitignore 忽略。
--verify 供 Git pre-commit 调用：HEAD 或文档内容变化后必须重新开工。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = ROOT / ".runtime" / "preflight.json"
DEFAULT_DOCS = (
    "AGENTS.md",
    "README.md",
    "文档/架构/系统架构.md",
    "tests/判据/清单.md",
)
MAX_AGE_HOURS = 24


def _git(*args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if done.returncode != 0:
        raise RuntimeError((done.stderr or done.stdout or "git 命令失败").strip())
    return done.stdout.strip()


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _doc_paths(extra: list[str]) -> list[Path]:
    names = list(DEFAULT_DOCS)
    for item in extra:
        if item not in names:
            names.append(item)
    paths = [ROOT / name for name in names]
    missing = [str(path.relative_to(ROOT)) for path in paths if not path.is_file()]
    if missing:
        raise SystemExit("缺少开工文档：" + "、".join(missing))
    return paths


def _record(args: argparse.Namespace) -> int:
    if not args.task.strip() or not args.accept.strip():
        raise SystemExit("--task 和 --accept 都必须填写")
    paths = _doc_paths(args.doc)
    marker = {
        "schema": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "task": args.task.strip(),
        "accept": args.accept.strip(),
        "head": _git("rev-parse", "HEAD"),
        "status": _git("status", "--short"),
        "docs": {str(path.relative_to(ROOT)): _digest(path) for path in paths},
    }
    MARKER.parent.mkdir(parents=True, exist_ok=True)
    MARKER.write_text(json.dumps(marker, ensure_ascii=False, indent=2), encoding="utf-8")
    print("开工记录已写入：" + str(MARKER))
    print("HEAD：" + marker["head"])
    print("已读文档：" + "、".join(marker["docs"]))
    print("验收：" + marker["accept"])
    return 0


def _verify(_: argparse.Namespace) -> int:
    if not MARKER.is_file():
        print("拒绝提交：没有 .runtime/preflight.json；先运行 tools/开工检查.py。", file=sys.stderr)
        return 1
    try:
        marker = json.loads(MARKER.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"拒绝提交：开工记录不可读：{exc}", file=sys.stderr)
        return 1
    if not marker.get("accept") or not marker.get("task"):
        print("拒绝提交：开工记录缺少任务或验收命令。", file=sys.stderr)
        return 1
    current_head = _git("rev-parse", "HEAD")
    marker_head = str(marker.get("head") or "")
    if marker_head != current_head:
        ancestor = subprocess.run(
            ["git", "merge-base", "--is-ancestor", marker_head, current_head],
            cwd=ROOT,
            capture_output=True,
            check=False,
        )
        if ancestor.returncode != 0:
            print("拒绝提交：HEAD 已变化；重新运行 tools/开工检查.py。", file=sys.stderr)
            return 1
    try:
        created = datetime.fromisoformat(str(marker["created_at"]))
    except (KeyError, ValueError):
        print("拒绝提交：开工记录时间无效。", file=sys.stderr)
        return 1
    age = datetime.now(timezone.utc) - created
    if age.total_seconds() > MAX_AGE_HOURS * 3600:
        print(f"拒绝提交：开工记录超过 {MAX_AGE_HOURS} 小时；重新检查。", file=sys.stderr)
        return 1
    for name, expected in marker.get("docs", {}).items():
        path = ROOT / name
        if not path.is_file() or _digest(path) != expected:
            print(f"拒绝提交：开工后文档已变化：{name}；重新检查。", file=sys.stderr)
            return 1
    print("开工记录有效。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="开工前记录文档、HEAD 与验收命令")
    parser.add_argument("--task", default="", help="本次任务")
    parser.add_argument("--accept", default="", help="验收命令")
    parser.add_argument("--doc", action="append", default=[], help="额外必读文档，可重复")
    parser.add_argument("--verify", action="store_true", help="校验记录，不写新记录")
    args = parser.parse_args()
    return _verify(args) if args.verify else _record(args)


if __name__ == "__main__":
    raise SystemExit(main())

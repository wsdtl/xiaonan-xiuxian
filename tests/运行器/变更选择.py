"""按变更路径选择判据；只读 COVERS 声明，不导入判据模块。"""
from __future__ import annotations

import ast
import fnmatch
import json
import os
import pathlib
import subprocess
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parents[2]
CRITERIA_ROOT = ROOT / "tests" / "判据"
CACHE_VERSION = 1
CACHE_PATH = ROOT / "_输出" / "缓存" / "判据.json"

#: 导入选择器的进程（运行器）把 pytest 子进程标记成「按变更选」，
#: conftest 用这个标记放行超过文件数上限的分片；直接跑 pytest 没有这个标记。
os.environ.setdefault("GAME_TEST_SCOPE", "selected")


@dataclass(frozen=True)
class Criterion:
    path: pathlib.Path
    covers: tuple[str, ...]
    always: bool
    description: str

    @property
    def relative(self) -> str:
        return self.path.relative_to(ROOT).as_posix()


def _literal(node: ast.AST) -> object:
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError):
        return None


def _criteria_paths() -> list[pathlib.Path]:
    return [
        path
        for path in sorted(CRITERIA_ROOT.rglob("*.py"))
        if "__pycache__" not in path.parts
    ]


def _fingerprints(paths: list[pathlib.Path]) -> dict[str, tuple[int, int]]:
    values: dict[str, tuple[int, int]] = {}
    for path in paths:
        stat = path.stat()
        values[path.relative_to(ROOT).as_posix()] = (stat.st_mtime_ns, stat.st_size)
    return values


def _read_cache_rows() -> dict[str, dict]:
    try:
        payload = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    if payload.get("version") != CACHE_VERSION:
        return {}
    rows = payload.get("criteria")
    return rows if isinstance(rows, dict) else {}


def _criterion_from_row(
    path: pathlib.Path, row: object, fingerprint: tuple[int, int]
) -> Criterion | None:
    if not isinstance(row, dict) or row.get("fingerprint") != list(fingerprint):
        return None
    covers = row.get("covers")
    always = row.get("always")
    description = row.get("description")
    if not isinstance(covers, list) or not isinstance(always, bool):
        return None
    if not isinstance(description, str):
        return None
    return Criterion(
        path, tuple(str(item) for item in covers), always, description
    )


def _parse_criterion(path: pathlib.Path) -> Criterion:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    covers: tuple[str, ...] = ()
    always = False
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        if target.id == "COVERS":
            value = _literal(node.value)
            if isinstance(value, (list, tuple)):
                covers = tuple(str(item) for item in value)
        elif target.id == "ALWAYS":
            always = bool(_literal(node.value))
    return Criterion(path, covers, always, ast.get_docstring(tree) or "")


def _write_cache(
    paths: list[pathlib.Path], fingerprints: dict[str, tuple[int, int]], criteria: list[Criterion]
) -> None:
    rows = {
        item.relative: {
            "fingerprint": list(fingerprints[item.relative]),
            "covers": list(item.covers),
            "always": item.always,
            "description": item.description,
        }
        for item in criteria
    }
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        temporary = CACHE_PATH.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({"version": CACHE_VERSION, "criteria": rows}, ensure_ascii=False),
            encoding="utf-8",
        )
        temporary.replace(CACHE_PATH)
    except OSError:
        pass


def load_criteria() -> list[Criterion]:
    paths = _criteria_paths()
    fingerprints = _fingerprints(paths)
    rows = _read_cache_rows()
    criteria: list[Criterion] = []
    for path in paths:
        relative = path.relative_to(ROOT).as_posix()
        item = _criterion_from_row(path, rows.get(relative), fingerprints[relative])
        criteria.append(item if item is not None else _parse_criterion(path))
    _write_cache(paths, fingerprints, criteria)
    return criteria


def changed_files() -> list[str]:
    changed: set[str] = set()
    commands = (
        ("git", "-c", "core.quotePath=false", "diff", "--no-renames", "--name-only", "HEAD"),
        (
            "git",
            "-c",
            "core.quotePath=false",
            "ls-files",
            "--others",
            "--exclude-standard",
        ),
    )
    for command in commands:
        try:
            done = subprocess.run(
                command,
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
        except OSError as exc:
            raise RuntimeError("无法读取 Git 变更，未运行判据") from exc
        if done.returncode != 0:
            reason = (done.stderr or done.stdout or "未提供错误信息").strip()
            raise RuntimeError(f"无法读取 Git 变更，未运行判据：{reason}")
        for line in (done.stdout or "").splitlines():
            value = line.strip()
            if value:
                changed.add(value.replace("\\", "/"))
    return sorted(changed)


def _matches(path: str, pattern: str) -> bool:
    if pattern.endswith("/"):
        return path.startswith(pattern)
    if "*" in pattern or "?" in pattern:
        return fnmatch.fnmatch(path, pattern)
    return path == pattern


def _is_self(item: Criterion, path: str) -> bool:
    return path == item.relative


def _is_test_infrastructure(path: str) -> bool:
    if path == "pytest.ini":
        return True
    return path.startswith("tests/") and not path.startswith("tests/判据/")


def _is_project_doc(path: str) -> bool:
    """识别不单独触发判据的文档路径。"""
    return path.endswith(".md") or path.startswith("文档/")


def _criterion_paths(changed: list[str]) -> list[str]:
    if all(_is_project_doc(path) for path in changed):
        return []
    return [
        path for path in changed
        if not _is_project_doc(path) or (
            path.endswith(".md") and (
                path.startswith("assist_router/templates/")
                or fnmatch.fnmatchcase(path, "plugins/*/templates/*.md")
            )
        )
    ]


def _is_covered(item: Criterion, path: str) -> bool:
    if item.always or _is_self(item, path) or _is_test_infrastructure(path):
        return True
    return any(_matches(path, pattern) for pattern in item.covers)


def select_criteria(criteria: list[Criterion], changed: list[str]) -> list[Criterion]:
    paths = _criterion_paths(changed)
    return [item for item in criteria if any(_is_covered(item, path) for path in paths)]


# These foundations must retain executable coverage. Ordinary content and presentation
# are checked against their domain documentation, without creating coverage obligations.
CORE_PATHS = (
    "plugins/xiuxian/game/core/database/", "plugins/xiuxian/game/core/asset/", "plugins/xiuxian/game/core/combat/",
    "plugins/xiuxian/game/core/data/", "plugins/xiuxian/game/app.py",
)


def review_paths(criteria: list[Criterion], changed: list[str]) -> list[str]:
    """没有自动覆盖的普通路径，交由领域说明交叉核对。"""
    return [
        path for path in _criterion_paths(changed)
        if not any(_is_covered(item, path) for item in criteria)
    ]


def uncovered_paths(criteria: list[Criterion], changed: list[str]) -> list[str]:
    """仅核心基础路径缺少自动覆盖时阻断。"""
    return [path for path in review_paths(criteria, changed)
            if any(_matches(path, pattern) for pattern in CORE_PATHS)]

"""按变更路径选择判据；只读 COVERS 声明，不导入判据模块。"""
from __future__ import annotations

import ast
import fnmatch
import json
import pathlib
import subprocess
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parents[2]
CRITERIA_ROOT = ROOT / "tests" / "判据"
ROUTES_PATH = ROOT / "tests" / "路由" / "旧测试.json"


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


def load_criteria() -> list[Criterion]:
    criteria: list[Criterion] = []
    for path in sorted(CRITERIA_ROOT.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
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
        criteria.append(
            Criterion(path, covers, always, ast.get_docstring(tree) or "")
        )
    if ROUTES_PATH.is_file():
        for row in json.loads(ROUTES_PATH.read_text(encoding="utf-8")):
            criteria.append(
                Criterion(
                    ROOT / str(row["path"]),
                    tuple(str(item) for item in row.get("covers") or ()),
                    False,
                    str(row.get("description") or ""),
                )
            )
    return criteria


def changed_files() -> list[str]:
    changed: set[str] = set()
    commands = (
        ("git", "-c", "core.quotePath=false", "diff", "--name-only", "HEAD"),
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
        except OSError:
            continue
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
    if path.startswith("tests/test_") and path.endswith(".py"):
        return False
    return path.startswith("tests/") and not path.startswith("tests/判据/")


def _is_covered(item: Criterion, path: str) -> bool:
    if item.always or _is_self(item, path) or _is_test_infrastructure(path):
        return True
    return any(_matches(path, pattern) for pattern in item.covers)


def select_criteria(criteria: list[Criterion], changed: list[str]) -> list[Criterion]:
    return [
        item for item in criteria if any(_is_covered(item, path) for path in changed)
    ]


def uncovered_paths(criteria: list[Criterion], changed: list[str]) -> list[str]:
    return [
        path
        for path in changed
        if not any(_is_covered(item, path) for item in criteria)
    ]

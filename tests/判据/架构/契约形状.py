"""判据 架构-契约形状

域：架构
规则来源：文档/规范/契约数据建模.md。
判什么：contracts.py 中的 dataclass 必须冻结；已有 kind: str 结果包登记在白名单，新增必须使用 Literal。
不判什么：内部运行期对象、JSON/数据库正文、模板渲染值。
覆盖：COVERS 声明扫描的契约目录。
"""

from __future__ import annotations

import ast
from pathlib import Path

COVERS = ('plugins/xiuxian/game/core/', 'plugins/xiuxian/game/features/')
ALWAYS = False

ROOT = Path(__file__).resolve().parents[3]
GAME = ROOT / 'plugins' / 'xiuxian' / 'game'

# 本轮专项前已存在的 kind: str 契约。新增项不得再进此名单。
ALLOW_KIND_STR: set[str] = set()


def _classes(path: Path):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        decorators = node.decorator_list
        is_dataclass = any(
            (isinstance(d, ast.Name) and d.id == 'dataclass')
            or (isinstance(d, ast.Call) and getattr(d.func, 'id', None) == 'dataclass')
            for d in decorators
        )
        if is_dataclass:
            yield node, decorators


def test_contract_dataclasses_are_frozen():
    mutable = []
    for path in GAME.rglob('contracts.py'):
        for node, decorators in _classes(path):
            options = {
                kw.arg
                for d in decorators
                if isinstance(d, ast.Call)
                for kw in d.keywords
            }
            if 'frozen' not in options:
                mutable.append(f'{path.relative_to(GAME)}::{node.name}')
    assert mutable == [], f'契约 dataclass 必须 frozen: {mutable}'


def test_new_kind_str_contracts_are_literal():
    bad = []
    for path in GAME.rglob('contracts.py'):
        relative = path.relative_to(GAME).as_posix()
        for node, _ in _classes(path):
            annotations = {
                item.target.id: ast.unparse(item.annotation)
                for item in node.body
                if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
            }
            if annotations.get('kind') != 'str':
                continue
            if not node.name.endswith(('Entry', 'ViewResult', 'QueryResult')):
                continue
            key = f'{relative}::{node.name}'
            if key not in ALLOW_KIND_STR:
                bad.append(key)
    assert bad == [], f'新增 kind: str 契约必须改用 Literal: {bad}'

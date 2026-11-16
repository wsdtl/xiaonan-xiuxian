"""判据 架构-202｜文档覆盖门禁

域：架构 / 文档
规则来源：每个设计/架构文档必须在覆盖声明出现一次
判什么：没有漏登文档；covered 文档在核心设定索引有同路径条目；excluded 有理由
不判什么：不判关键词质量、不判数值正确
覆盖：tests/判据/架构/文档覆盖.json、核心设定索引.json 与本判据。
反例：新增设计文档但没进入双份索引
"""
from __future__ import annotations

import json
from pathlib import Path

COVERS = ("tests/判据/架构/文档覆盖.json", "tests/判据/架构/核心设定索引.json", "tests/判据/架构/文档覆盖门禁.py")
ALWAYS = False

ROOT = Path("文档")
COVERAGE = Path(__file__).with_name("文档覆盖.json")
INDEX = Path(__file__).with_name("核心设定索引.json")


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_every_design_and_architecture_doc_is_declared() -> None:
    declaration = _load(COVERAGE)
    index = _load(INDEX)
    indexed_docs = {str(entry.get("文档") or "") for entry in index["条目"]}
    for group, folder in (("设计", "文档/设计"), ("架构", "文档/架构")):
        declared = declaration.get(group)
        assert isinstance(declared, dict), group
        actual = {path.name for path in Path(folder).glob("*.md")}
        assert set(declared) == actual, (
            f"{group}文档覆盖不一致：缺 {actual - set(declared)}，多 {set(declared) - actual}"
        )
        for name, state in declared.items():
            status = str(state.get("状态") or "")
            assert status in {"covered", "excluded"}, (name, status)
            path = f"{folder}/{name}"
            if status == "covered":
                assert path in indexed_docs, f"covered 文档没有索引条目：{path}"
            else:
                assert str(state.get("理由") or "").strip(), f"excluded 文档缺理由：{path}"

"""判据 架构-201｜核心设定双份

域：架构 / 文档
规则来源：核心设定同时保存在设计文档和对应代码注释，方便交叉核对
判什么：索引中的文档关键词能在文档找到，代码关键词能在代码找到
不判什么：不判注释文风、不判运行时行为
覆盖：tests/判据/架构/核心设定索引.json 与本判据。维护约定见 tests/说明.md。
反例：只改文档不改注释，或只改注释不改文档
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

COVERS = ("tests/判据/架构/核心设定索引.json", "tests/判据/架构/核心设定双份.py")
ALWAYS = False

INDEX = Path(__file__).with_name("核心设定索引.json")


def _text(path: str) -> str:
    target = Path(path)
    assert target.is_file(), f"缺少双份文件：{path}"
    return target.read_text(encoding="utf-8")


def test_core_settings_have_two_copies() -> None:
    raw = json.loads(_text(str(INDEX)))
    assert isinstance(raw, Mapping)
    entries = raw.get("条目")
    assert isinstance(entries, list) and entries, "核心设定索引不能为空"
    seen: set[str] = set()
    for entry in entries:
        assert isinstance(entry, Mapping)
        setting_id = str(entry.get("id") or "").strip()
        assert setting_id and setting_id not in seen, f"条目编号为空或重复：{setting_id}"
        seen.add(setting_id)
        document = _text(str(entry.get("文档") or ""))
        doc_terms = entry.get("文档关键词")
        assert isinstance(doc_terms, list) and doc_terms, setting_id
        for term in doc_terms:
            assert str(term) in document, f"{setting_id} 文档缺少：{term}"
        code_paths = entry.get("代码")
        code_terms = entry.get("代码关键词")
        assert isinstance(code_paths, list) and code_paths, setting_id
        assert isinstance(code_terms, list) and code_terms, setting_id
        code_texts = [_text(str(path)) for path in code_paths]
        for term in code_terms:
            assert any(str(term) in text for text in code_texts), (
                f"{setting_id} 代码缺少：{term}"
            )

"""判据 数据-165｜JSON格式

域：数据
规则来源：data/说明.md 与仓库 CRLF、两空格缩进约定
判什么：全部 data JSON 为 UTF-8、CRLF、两空格规范缩进、末尾换行
不判什么：不判字段内容与语义
覆盖：data/
反例：新增文件用 LF，或数组被压成一行
"""
from __future__ import annotations

import json
from pathlib import Path

COVERS = ("data/",)
ALWAYS = False


def test_all_data_json_use_canonical_format() -> None:
    errors: list[str] = []
    for path in Path("data").rglob("*.json"):
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        if raw.startswith(b"\xef\xbb\xbf"):
            errors.append(f"{path}: 带 UTF-8 BOM")
            continue
        crlf = raw.count(b"\r\n")
        if raw.count(b"\n") != crlf or b"\r" in raw.replace(b"\r\n", b""):
            errors.append(f"{path}: 不是纯 CRLF")
            continue
        if not raw.endswith(b"\r\n"):
            errors.append(f"{path}: 缺末尾换行")
            continue
        value = json.loads(text)
        canonical = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
        if text != canonical.replace("\n", "\r\n"):
            errors.append(f"{path}: 缩进/空格不符合两空格规范")
    assert not errors, "\n".join(errors[:20])

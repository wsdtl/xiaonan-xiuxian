"""判据 数据-002｜引文唯一

域：数据
规则来源：data/ 说明的引文唯一口径
判什么：按归一化后的引文文本查重，跨数据集、跨文件；两处以上即失败。
不判什么：不判引文是否符合史实、是否切题，也不判卡面正文。
覆盖：见 COVERS。
反例：两件不同实体在说明里引用同一句《道德经》。
"""
from __future__ import annotations

import json
import pathlib
import re

COVERS = ("data/",)
ALWAYS = False

ROOT = pathlib.Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
QUOTE_PATTERN = re.compile(r"(?:云|曰|谓)[：:]\s*“([^”]+)”")


def test_quotes_are_unique() -> None:
    seen: dict[str, list[str]] = {}
    for path in sorted(DATA.rglob("*.json")):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue

        def walk(value: object) -> None:
            if isinstance(value, dict):
                description = value.get("说明")
                if isinstance(description, str):
                    name = str(value.get("名称") or value.get("编号") or path.name)
                    for quote in QUOTE_PATTERN.findall(description):
                        normalized = re.sub(r"\s+", "", quote)
                        seen.setdefault(normalized, []).append(
                            f"{path.relative_to(ROOT)}:{name}"
                        )
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(document)

    issues = [
        f"『{quote}』×{len(places)}：{'；'.join(places[:6])}"
        for quote, places in seen.items()
        if len(places) > 1
    ]
    assert not issues, issues

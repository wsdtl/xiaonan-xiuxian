"""判据 数据-108｜文件名契约

域：数据
规则来源：一个实体一个文件，文件名必须是 编号-名称
判什么：所有带编号与名称的 JSON 实体，文件名与内容一致。
不判什么：不判纯规则/展示配置文件。
覆盖：见 COVERS。
反例：改名后文件名没跟上，脚本或池按名字找不到。
"""
import json
from pathlib import Path

COVERS = ("data/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_entity_filenames_match_content() -> None:
    offenders = []
    for path in (ROOT / "data").rglob("*.json"):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(value, dict) or "编号" not in value or "名称" not in value:
            continue
        expected = f"{value['编号']}-{value['名称']}.json"
        if path.name != expected:
            offenders.append(f"{path.relative_to(ROOT)} != {expected}")
    assert offenders == []

"""判据 数据-129｜目录归属

域：数据
规则来源：每个 data JSON 都必须被某个组件的读取规则声明
判什么：全量 JSON（组件清单除外）都能匹配至少一个组件路径。
不判什么：不判数据集内容是否正确。
覆盖：见 COVERS。
反例：新增文件放进 data，但没有任何组件读取它。
"""
import fnmatch
import json
from pathlib import Path

COVERS = ("data/**/组件.json",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_every_data_file_has_a_reader() -> None:
    root = ROOT / "data"
    patterns: list[str] = []
    for component in root.rglob("组件.json"):
        value = json.loads(component.read_text(encoding="utf-8"))
        for row in value.get("读取规则", ()):
            path = row.get("路径")
            if isinstance(path, str):
                patterns.append(path)
    assert patterns
    patterns = list(dict.fromkeys(patterns))
    orphans = []
    for path in root.rglob("*.json"):
        if path.name == "组件.json":
            continue
        relative = path.relative_to(root).as_posix()
        if not any(fnmatch.fnmatch(relative, pattern) for pattern in patterns):
            orphans.append(relative)
    assert not orphans, orphans

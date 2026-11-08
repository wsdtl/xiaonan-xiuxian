"""判据 数据-131｜旧词与占位

域：数据
规则来源：旧字段不能靠“没人读”继续留在 data 里
判什么：全量 data 文本不出现药引、方向NNN、器阶材料、weapon_attack；占位只允许占位构筑。
不判什么：不判剧情里的正常“旧”字。
覆盖：见 COVERS。
反例：丹药又出现药引，或普通武器说明里又出现方向NNN。
"""
import re
from pathlib import Path

COVERS = ("data/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]

BANNED = ("药引", "器阶材料", "weapon_attack", "TODO", "FIXME", "待补")
DIRECTION = re.compile(r"方向\d{3}")


def test_data_has_no_legacy_words_or_placeholders() -> None:
    failures = []
    for path in (ROOT / "data").rglob("*"):
        if not path.is_file() or path.suffix not in {".json", ".md"}:
            continue
        text = path.read_text(encoding="utf-8")
        relative = path.relative_to(ROOT).as_posix()
        for word in BANNED:
            if word in text:
                failures.append(f"{relative}: {word}")
        if DIRECTION.search(text):
            failures.append(f"{relative}: 方向NNN")
        if "辅材" in text and not (
            relative.startswith("data/玩法/宗门/演阵台/")
            or relative == "data/物品/说明.md"
        ):
            failures.append(f"{relative}: 辅材")
    assert not failures, failures

"""判据 数据-160｜派生属性直写

域：数据 / 战斗
规则来源：攻击、神识只由力量派生，不能在任何状态属性里直接写入
判什么：全库 data 中，状态.属性不得出现攻击/神识
不判什么：不判具体数值与状态强度
覆盖：data/、game/core/combat/mechanics.py
反例：兵势阶位状态、功法状态或血脉状态直接写攻击
"""
import json
from pathlib import Path

COVERS = ("data/", "game/core/combat/mechanics.py")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]
BASE = {"力量", "气血上限", "血气上限", "神魂上限", "精神上限", "防御", "速度"}
DERIVED = {"攻击", "神识"}


def test_status_attributes_do_not_write_derived_values() -> None:
    failures: list[tuple[str, str]] = []

    def walk(value, path: str) -> None:
        if isinstance(value, dict):
            status = value.get("状态")
            if isinstance(status, dict):
                for key in dict(status.get("属性") or {}):
                    if key in DERIVED:
                        failures.append((path, str(key)))
                    elif key not in BASE:
                        failures.append((path, str(key)))
                for key in dict(status.get("百分比属性") or {}):
                    if key in DERIVED:
                        failures.append((path, str(key)))
            for child in value.values():
                walk(child, path)
        elif isinstance(value, list):
            for child in value:
                walk(child, path)

    for path in (ROOT / "data").rglob("*.json"):
        walk(json.loads(path.read_text(encoding="utf-8")), path.relative_to(ROOT).as_posix())
    assert not failures, failures

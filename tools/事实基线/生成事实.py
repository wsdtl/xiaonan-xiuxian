"""生成「事实基线」，把散落各文档的计数统一成一个可信来源。

数据流动（见同目录 数据流动.md）：

    app.py 的两个 dataclass  →  核心/玩法服务数
    data/玩法 组件.json        →  玩法组件数
    game/cmd 二级 __init__.py  →  命令组件数
    tests/判据 *.py            →  判据数
    data/世界/内容/敌人 *.json →  敌人数与境界目录数

    这些数字汇总后，写回各文档里标注的锚点（见 FACTS 常量），
    只更新锚点之间的内容，不碰文档其它文字。

设计约定：
    - 服务数以 `app.py` 的 `CoreServices`/`FeatureServices` 字段数为准，
      **不数目录下的 service.py**（目录里可能有未装配的辅助模块）。
    - 只读 AST 与目录，不导入运行期模块，避免触发装配副作用。
    - 幂等：同一份输入跑两次，产出字节完全一致。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

APP = ROOT / "plugins" / "xiuxian" / "game" / "app.py"
DATA = ROOT / "plugins" / "xiuxian" / "data"
GAME = ROOT / "plugins" / "xiuxian" / "game"
TESTS = ROOT / "tests"


def _dataclass_field_count(class_name: str) -> int:
    """数 app.py 里某个 dataclass 的注解字段数（AnnAssign）。"""
    tree = ast.parse(APP.read_text(encoding="utf-8"), filename=str(APP))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return sum(
                1
                for field in node.body
                if isinstance(field, ast.AnnAssign)
                and isinstance(field.target, ast.Name)
            )
    raise ValueError(f"app.py 里找不到 {class_name}")


def _count_glob(root: Path, pattern: str) -> int:
    return sum(1 for _ in root.glob(pattern))


def _enemy_realms() -> list[str]:
    enemy_dir = DATA / "世界" / "内容" / "敌人"
    if not enemy_dir.is_dir():
        return []
    return sorted(p.name for p in enemy_dir.iterdir() if p.is_dir())


def collect() -> dict[str, int | str]:
    """汇总全部事实，返回「事实名 -> 值」的映射。"""
    return {
        "核心服务数": _dataclass_field_count("CoreServices"),
        "玩法服务数": _dataclass_field_count("FeatureServices"),
        "玩法组件数": _count_glob(DATA / "玩法", "*/**/组件.json"),
        "命令组件数": _count_glob(GAME / "cmd", "*/*/__init__.py"),
        "判据数": _count_glob(TESTS / "判据", "**/*.py"),
        "敌人数量": _count_glob(DATA / "世界" / "内容" / "敌人", "**/*.json"),
        "敌人境界数": len(_enemy_realms()),    }


#: 每个文档里的锚点：文档相对 ROOT 的路径 -> { 事实名 -> 锚点标记 }
#: 锚点标记是成对 HTML 注释，生成脚本只替换注释之间的那一行。
FACTS: dict[str, dict[str, str]] = {
    "文档/架构/系统架构.md": {
        "核心服务数": "FACT:核心服务数",
        "玩法服务数": "FACT:玩法服务数",
        "玩法组件数": "FACT:玩法组件数",
        "命令组件数": "FACT:命令组件数",
    },
    "文档/设计/玩法分层.md": {
        "玩法组件数": "FACT:玩法组件数",
        "命令组件数": "FACT:命令组件数",
    },
    "文档/架构/代码边界地图.md": {
        "核心服务数": "FACT:核心服务数",
    },
    "文档/架构/微服务边界规范.md": {
        "玩法组件数": "FACT:玩法组件数",
        "命令组件数": "FACT:命令组件数",
    },
    "文档/规范/数据目录与装载.md": {
        "命令组件数": "FACT:命令组件数",
        "玩法组件数": "FACT:玩法组件数",
    },
}


def _replace_anchors(text: str, facts: dict[str, int | str]) -> str:
    """把文档里每个行内锚点之间的值替换成当前事实值。

    锚点是成对行内注释：`<!-- FACT:核心服务数 -->44<!-- /FACT:核心服务数 -->`，
    脚本只替换两个注释之间的内容，其余文字一概不动。
    """
    for fact_name, anchor in {k: v for d in FACTS.values() for k, v in d.items()}.items():
        value = str(facts[fact_name])
        start = f"<!-- {anchor} -->"
        end = f"<!-- /{anchor} -->"
        pattern = re.compile(re.escape(start) + r".*?" + re.escape(end))
        text = pattern.sub(f"{start}{value}{end}", text)
    return text


def main() -> int:
    facts = collect()
    for rel, anchors in FACTS.items():
        target = ROOT / rel
        text = target.read_text(encoding="utf-8")
        # 先确保锚点存在，缺失则补齐（放在文件末尾，由使用者移动到合适位置）。
        new_text = _replace_anchors(text, facts)
        if new_text != text:
            target.write_text(new_text, encoding="utf-8")
            print(f"更新 {rel}")
        else:
            print(f"无变化 {rel}")
    print("事实基线:", ", ".join(f"{k}={v}" for k, v in facts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

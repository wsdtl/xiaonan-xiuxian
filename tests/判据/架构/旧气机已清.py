"""判据 架构-101｜旧气机已清

域：架构
规则来源：气机整套机制删除，不保留兼容
判什么：游戏 Python 源码里不再出现“气机”这个旧构筑类别。
不判什么：不判历史文档与 git 历史。
覆盖：见 COVERS。
反例：旧气机分支、旧类别映射或旧错误文案回流。
"""
from pathlib import Path

COVERS = ("game/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_no_qiji_in_python() -> None:
    offenders = [
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "game").rglob("*.py")
        if "气机" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []

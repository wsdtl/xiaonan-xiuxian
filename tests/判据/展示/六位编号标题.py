"""判据 展示-002｜六位编号标题

域：展示
规则来源：命令层展示契约
判什么：命令层 send_game_reply 的 title 不得写死六位编号，标题只用名称。
不判什么：不判正文里的编号、日志与数据文件。
覆盖：见 COVERS。
反例：title 写成“400001-负甲听潮”。
"""
from tests.支持.原测试.展示来源 import *

COVERS = ("game/cmd/",)
ALWAYS = False


def test_no_literal_six_digit_title_in_command_layer() -> None:
    offenders: list[str] = []
    for path in Path("game/cmd").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Name) or node.func.id != "send_game_reply":
                continue
            for keyword in node.keywords:
                if keyword.arg != "title" or not isinstance(keyword.value, ast.Constant):
                    continue
                if re.search(r"(?<!\d)\d{6}(?!\d)", str(keyword.value.value)):
                    offenders.append(f"{path}:{node.lineno}")
    assert not offenders, offenders

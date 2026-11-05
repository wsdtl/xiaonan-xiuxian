"""判据 规范-001｜命名

域：规范
规则来源：全项目一个名字一个语义；驱动器不拿 user_id 表示平台用户
判什么：代码里没有旧泛称、没有 import alias、没有 X as X。
不判什么：不判 QQ 原始 payload 字典键、data 中文键与历史日志正文。
覆盖：game/、launch/、assist_router/。
反例：新增一个 user_id 参数，或 from x import y as z。
"""
import ast
from pathlib import Path

COVERS = ("game/", "launch/", "assist_router/")
ALWAYS = True

BANNED_NAMES = {
    "user_id",
    "sender_id",
    "sender_name",
    "chat_id",
    "bot_key",
    "route_user_id",
    "route_group_id",
    "target_id",
    "group_id",
}


def test_code_names_are_canonical() -> None:
    root = Path(__file__).resolve().parents[3]
    bad: list[str] = []
    for base in ("game", "launch", "assist_router"):
        for path in (root / base).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.alias) and node.asname:
                    bad.append(f"{path}:{node.lineno}: alias {node.name} as {node.asname}")
                if isinstance(node, ast.Name) and node.id in BANNED_NAMES:
                    bad.append(f"{path}:{node.lineno}: name {node.id}")
                if isinstance(node, ast.arg) and node.arg in BANNED_NAMES:
                    bad.append(f"{path}:{node.lineno}: arg {node.arg}")
                if isinstance(node, ast.keyword) and node.arg in BANNED_NAMES:
                    bad.append(f"{path}:{node.lineno}: keyword {node.arg}")
    assert not bad, "\n".join(bad)


def test_identity_contract_fields_are_explicit() -> None:
    from launch.adapter.context import MessageContext, ReplyTarget

    assert "game_user_id" in MessageContext.__dataclass_fields__
    assert "qq_uin" in MessageContext.__dataclass_fields__
    assert "qq_group_id" in MessageContext.__dataclass_fields__
    assert "platform_user_id" in ReplyTarget.__dataclass_fields__
    assert "delivery_target_id" in ReplyTarget.__dataclass_fields__
    assert "user_id" not in ReplyTarget.__dataclass_fields__
    assert "target_id" not in ReplyTarget.__dataclass_fields__

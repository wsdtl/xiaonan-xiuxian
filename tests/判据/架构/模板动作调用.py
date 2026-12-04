"""判据 架构-模板动作调用

域：架构
规则来源：消息协议说明的 actions 与 call 约定。
判什么：call 由回复 md 声明标签与显隐，代码只补命令/行为/样式；缺调用与未满足条件的行为。
不判什么：具体玩法按钮、界面样式与文案。
覆盖：COVERS 声明本文件实际执行的模板协议路径。
"""

from __future__ import annotations

import asyncio
import pathlib
from urllib.parse import quote

import pytest

from message import ActionCall, SendAction
from message.md_templates import MarkdownTemplate, MarkdownTemplateError

COVERS = (
    "message/md_templates.py",
    "message/contracts.py",
    "plugins/xiuxian/game/cmd/exits.py",
    "plugins/xiuxian/game/cmd/查看与工具/帮助/branches.py",
    "plugins/xiuxian/templates/帮助-分支.md",
)

ALWAYS = False


def _template(tmp_path, actions: str) -> pathlib.Path:
    path = tmp_path / "回复-测试.md"
    path.write_text("---\nactions:\n" + actions + "---\n正文\n", encoding="utf-8")
    return path


def test_call_supplies_command_and_template_supplies_label(tmp_path):
    path = _template(tmp_path, '''
  展示:
    label: "{{标题}}按钮"
    call: demo.action
    if: 显示
''')
    markdown, actions = MarkdownTemplate.load(path).render_document(
        {"标题": "测试", "显示": True},
        calls={"demo.action": ActionCall("demo.action", "执行 1", style="primary")},
    )
    assert markdown.strip() == "正文"
    assert [(item.action_id, item.label, item.data, item.behavior, item.style) for item in actions] == [
        ("demo.action", "测试按钮", "执行 1", "callback", "primary"),
    ]


def test_missing_call_is_an_error(tmp_path):
    path = _template(tmp_path, '''
  展示:
    label: "按钮"
    call: demo.missing
''')
    with pytest.raises(MarkdownTemplateError, match="call 未解析"):
        MarkdownTemplate.load(path).render_document({}, calls={})


def test_optional_call_skips_missing(tmp_path):
    path = _template(tmp_path, '''
  展示:
    label: "按钮"
    call: demo.missing
    optional: true
''')
    markdown, actions = MarkdownTemplate.load(path).render_document({}, calls={})
    assert markdown.strip() == "正文"
    assert actions == ()


def test_call_group_expands_dynamic_members(tmp_path):
    path = tmp_path / "回复-测试.md"
    path.write_text(chr(10).join((
        "---", "actions:", "  名册:", "    source: values",
        "    group: 道侣名册", "---", "正文", "",
    )), encoding="utf-8")
    markdown, actions = MarkdownTemplate.load(path).render_document(
        {"道侣名册": (SendAction("view.1", "李洛克", "查看 1"),)},
    )
    assert markdown.strip() == "正文"
    assert [(item.action_id, item.label, item.data) for item in actions] == [
        ("view.1", "李洛克", "查看 1"),
    ]


def test_false_condition_skips_missing_call(tmp_path):
    path = _template(tmp_path, '''
  展示:
    label: "按钮"
    call: demo.missing
    if: 显示
''')
    markdown, actions = MarkdownTemplate.load(path).render_document({"显示": False}, calls={})
    assert markdown.strip() == "正文"
    assert actions == ()


@pytest.mark.parametrize("visible", (True, False))
def test_exit_fallback_uses_rendered_context_actions(tmp_path, visible):
    path = _template(tmp_path, """
  返回:
    command: 返回
    when: exits
  分页:
    source: values
    group: 分页
    if: 显示分页
  可选:
    call: unused
    if: 显示调用
  绑定:
    source: binding
""")
    _, actions = MarkdownTemplate.load(path).render_document(
        {"分页": (SendAction("next", "下一页", "查看 2"),), "显示分页": visible, "显示调用": False},
        sources={"binding": (SendAction("bind", "绑定", "bq"),)},
        calls={"unused": ActionCall("unused", "未显示")},
        use_exit_fallback=True,
    )
    assert [action.data for action in actions] == (["查看 2", "bq"] if visible else ["返回", "bq"])


def test_registered_branch_menu_projects_prefill_links(services, monkeypatch):
    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from launch.message_events import _extract_native_command_links
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game import cmd  # noqa: F401 - 装载正式命令注册

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def run():
        result = await LocalEventHandler.dispatch(game_user_id="branch-choice", raw_message="去|前往 天衡城")
        assert result.matched
        (reply,) = result.replies
        message = reply.message
        assert message.kind == "markdown"
        _, links = _extract_native_command_links(message.content, ())
        commands = ("去 天衡城", "前往 天衡城")
        assert [(link.data, link.behavior, link.submit) for link in links] == [
            (command, "fill", False) for command in commands
        ]
        qq = render_qq_message(message)
        assert qq["kind"] == "markdown"
        for command in commands:
            assert f"command={quote(command, safe='')}&enter=false&reply=false" in qq["markdown"]["content"]

    asyncio.run(run())

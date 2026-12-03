"""判据 架构-模板基础消息

域：架构
规则来源：消息协议说明的基础消息类型。
判什么：md 模板可以按 text/image/media 发送基础消息，且基础消息不挂 actions。
不判什么：具体业务模板、图片像素与媒体文件本身。
覆盖：COVERS 声明本文件实际执行的模板协议路径。
"""

from __future__ import annotations

import pytest

from message.md_templates import MarkdownTemplate, MarkdownTemplateError

COVERS = ("message/md_templates.py",)

ALWAYS = False

NL = chr(10)


def _write(tmp_path, frontmatter: str, body: str = "正文") -> MarkdownTemplate:
    path = tmp_path / "基础-测试.md"
    path.write_text("---" + NL + frontmatter + NL + "---" + NL + body + NL, encoding="utf-8")
    return MarkdownTemplate.load(path)


def test_text_template_renders_without_actions(tmp_path):
    template = _write(tmp_path, "kind: text", "你好 {{名称}}")

    assert template.kind == "text"
    assert template.render_document({"名称": "甲"}) == ("你好 甲" + NL, ())


def test_image_template_renders_path_and_caption(tmp_path):
    template = _write(
        tmp_path,
        "kind: image" + NL + 'image: "{{图片}}"',
        "图: {{说明}}",
    )

    assert template.kind == "image"
    image, caption = template.render_image({"图片": "a.png", "说明": "说明"})
    assert image == "a.png"
    assert caption.strip() == "图: 说明"


def test_media_template_renders_source_kind_name_and_caption(tmp_path):
    template = _write(
        tmp_path,
        "kind: media" + NL + 'media: "{{来源}}"' + NL + "media_kind: video" + NL + 'name: "{{名称}}"',
        "媒体: {{说明}}",
    )

    assert template.kind == "media"
    source, kind, name, caption = template.render_media(
        {"来源": "b.mp4", "名称": "b", "说明": "说明"}
    )
    assert (source, kind, name, caption.strip()) == ("b.mp4", "video", "b", "媒体: 说明")


def test_basic_template_rejects_actions(tmp_path):
    with pytest.raises(MarkdownTemplateError):
        _write(
            tmp_path,
            "kind: text" + NL + "actions:" + NL + "  x:" + NL + "    label: x" + NL + "    command: x",
        )

def test_control_lines_preserve_layout_and_command_projection(tmp_path):
    from launch.adapter.qq_protocol.render import render_qq_message
    from launch.message_events import snapshot_from_message
    from message.render import render_local_message

    path = tmp_path / "排版.md"
    path.write_text(
        "# 明细\n\n<!--if:有明细-->\n"
        "<!--for:行 in 条目-->\n"
        "- [{{行.名称}}](<cmd:look {{行.目标}}>)\n"
        "  - {{行.数量}}\n"
        "<!--endfor-->\n"
        "<!--else-->\n空\n<!--endif-->\n\n结束\n",
        encoding="utf-8",
    )
    template = MarkdownTemplate.load(path)
    message = template.render_message({
        "有明细": True, "条目": [{"名称": "甲", "目标": "1", "数量": 0}],
    })
    local = render_local_message(message)
    qq = render_qq_message(message)
    assert local.content == qq["markdown"]["content"] == (
        "# 明细\n\n- [甲](mqqapi://aio/inlinecmd?command=look%201&enter=false&reply=false)"
        "\n  - 0\n\n结束\n"
    )
    (action,) = snapshot_from_message(message).interactions
    assert (action.data, action.submit) == ("look 1", False)
    assert template.render({"有明细": False}) == "# 明细\n\n空\n\n结束\n"

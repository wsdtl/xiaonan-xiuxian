"""判据 架构-展示文本标点

域：架构
规则来源：文档/设计/展示文本规则.md（玩家可见文本一律英文半角标点）。
判什么：模板所有分支的固定正文、data JSON 字符串、卡面行接口输出不含全角标点。
不判什么：代码注释/docstring、解析字面量、平台后台页面。
覆盖：COVERS 声明本文件实际扫描的路径。
"""

from __future__ import annotations

import json
import pathlib

from message.md_templates import MarkdownTemplate
from plugins.xiuxian.game.core.combat.card_text import (
    ListenerDisplay,
    SkillDisplay,
    card_lines,
    effect_lines,
    listener_lines,
)

BANNED = "：，。；（）！？、「」【】"
ROOT = pathlib.Path(__file__).resolve().parents[3]

COVERS = (
    "plugins/xiuxian/templates/",
    "plugins/xiuxian/data/",
    "plugins/xiuxian/game/core/combat/card_text.py",
)

ALWAYS = False


def _literal_text(nodes):
    for node in nodes:
        if isinstance(node, str):
            yield node
        else:
            yield from _literal_text(node.body)
            if node.alternate is not None:
                yield from _literal_text(node.alternate)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _strings(item)


def test_player_text_uses_ascii_punctuation():
    for path in sorted((ROOT / "plugins/xiuxian/templates").glob("*.md")):
        template = MarkdownTemplate.load(path)
        for text in _literal_text(template._nodes):
            assert not any(char in text for char in BANNED), path.name

    for path in sorted((ROOT / "plugins/xiuxian/data").rglob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for text in _strings(data):
            assert not any(char in text for char in BANNED), (path, text)

    skill = SkillDisplay(
        ordinal="①", name="测试", energy=1, base_energy=1, per_target_energy=0,
        target_count=0, cooldown=None, maximum_uses=None, costs=(),
        effects=("效果：，。；（）！？、「」【】",),
    )
    listener = ListenerDisplay(
        observer="", camp="敌方", event="行动后", conditions=(), limits=(),
        effects=("效果：，。",),
    )
    outputs = [
        *card_lines({"主动": (skill,)}),
        *effect_lines(["效果：，。；（）！？、「」【】"]),
        *listener_lines([listener]),
    ]
    for text in outputs:
        assert not any(char in text for char in BANNED), text

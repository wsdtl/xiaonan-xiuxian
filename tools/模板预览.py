"""用正式渲染器预览已保存的 Markdown 回包，无需启动游戏。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from launch.message_events import snapshot_from_message
from message import ActionCall, MarkdownTemplate, PluginTemplates, SendAction


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    selected = parser.add_mutually_exclusive_group(required=True)
    selected.add_argument("--插件", choices=sorted(
        path.parent.name for path in (ROOT / "plugins").glob("*/templates") if path.is_dir()
    ), help="插件目录名，和 --分支 一起使用")
    selected.add_argument("--模板", type=Path, help="直接预览一份本地 .md 草稿")
    parser.add_argument("--分支", help="模板文件名，省略 .md")
    parser.add_argument("--数据", type=Path, help="包含模板字段的 JSON 文件")
    parser.add_argument("--场景", help="从 JSON 顶层选择一个具名场景")
    parser.add_argument("--输出", type=Path, help="将正文另存为 .md，供编辑器预览")
    args = parser.parse_args()
    if bool(args.插件) != bool(args.分支):
        parser.error("--插件 与 --分支 需要一起使用")
    if args.场景 and not args.数据:
        parser.error("--场景 需要配合 --数据")

    try:
        if args.插件:
            template = PluginTemplates(ROOT / "plugins" / args.插件).load(args.分支)
        else:
            template = MarkdownTemplate.load(args.模板)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    if args.输出 and (
        args.输出.suffix.lower() != ".md" or args.输出.resolve() == template.path.resolve()
    ):
        parser.error("--输出 请指定与模板不同的 .md 文件")

    try:
        values = json.loads(args.数据.read_text(encoding="utf-8-sig")) if args.数据 else {}
        if args.场景:
            values = values[args.场景]
        if not isinstance(values, dict):
            raise ValueError("预览数据必须是 JSON 对象")
        # A scenario can carry the same action inputs that the runtime supplies.
        options = {}
        if "数据" in values and isinstance(values["数据"], dict):
            options = {
                "calls": {key: ActionCall(**value) for key, value in values.get("调用", {}).items()},
                "sources": {key: tuple(SendAction(**item) for item in items)
                            for key, items in values.get("动作来源", {}).items()},
                "use_exit_fallback": values.get("优先使用上下文按钮", False),
            }
            values = values["数据"]
        message = template.render_message(values, **options)
        snapshot = snapshot_from_message(message)
        if args.输出:
            args.输出.write_text(snapshot.content, encoding="utf-8")
    except (KeyError, OSError, TypeError, ValueError, AttributeError) as exc:
        parser.error(f"{template.path}：{exc}")

    print(snapshot.content, end="" if snapshot.content.endswith("\n") else "\n")
    kinds = {"command_link": "行内链接"}
    behaviors = {"fill": "预填", "send": "立即发送", "callback": "回调", "link": "打开链接"}
    if snapshot.interactions:
        print("\n交互")
        for action in snapshot.interactions:
            kind = kinds.get(action.kind, "底部按钮")
            behavior = behaviors[action.behavior]
            print(f"  {kind} · {action.label} · {behavior} · {action.data!r}")


if __name__ == "__main__":
    main()

"""MD 测试组件：md <文本> 原样回发 markdown，用于实测 QQ 支持的格式。"""

from __future__ import annotations

from launch.adapter import MessageHandler
from message import RenderedTemplate, send


async def md_reply(message: str = "") -> None:
    if not (message or "").strip():
        await send(
            RenderedTemplate(
                "用法：`md` 后面接 Markdown 文本，原样回发测试格式。\n\n"
                "例：`md # 标题\n**加粗**`",
                (),
            )
        )
        return
    await send(RenderedTemplate(message, ()))


_registered = False


def setup() -> None:
    global _registered
    if _registered:
        return
    # plugin 置空 = 全局命令，不受「消息只路由到主插件」的过滤，群聊私聊都能用。
    MessageHandler.command("md", block=True, metadata={"plugin": ""})(md_reply)
    _registered = True


__all__ = ["setup"]

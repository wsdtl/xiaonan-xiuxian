"""MD 测试组件：md <文本> 原样回发 markdown，用于实测 QQ 支持的格式。"""

from __future__ import annotations

from launch.adapter import MessageHandler
from message import RenderedTemplate, send


@MessageHandler.command(
    "md", block=True, help={"category": "测试", "usage": ["md <文本>"]}
)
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


__all__ = ["md_reply"]

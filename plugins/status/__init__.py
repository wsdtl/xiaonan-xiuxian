"""服务器状态组件：只注册 status/状态 命令。"""

from __future__ import annotations

import asyncio
import os
import shutil
from dataclasses import replace
from pathlib import Path

from launch.adapter import MessageHandler
from message import PluginTemplates, RawText, send


_templates = PluginTemplates(Path(__file__).parent)


def _memory_percent() -> float | None:
    try:
        import psutil
    except ImportError:
        psutil = None
    if psutil is not None:
        return psutil.virtual_memory().percent
    if os.name == "nt":
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("length", ctypes.c_ulong),
                ("load", ctypes.c_ulong),
                ("total", ctypes.c_ulonglong),
                ("available", ctypes.c_ulonglong),
                ("total_page_file", ctypes.c_ulonglong),
                ("available_page_file", ctypes.c_ulonglong),
                ("total_virtual", ctypes.c_ulonglong),
                ("available_virtual", ctypes.c_ulonglong),
                ("available_extended_virtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.length = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return float(status.load)
    return None


def _cpu_percent() -> float | None:
    try:
        import psutil
    except ImportError:
        psutil = None
    if psutil is not None:
        return psutil.cpu_percent(interval=0.2)
    if os.name == "nt":
        import ctypes
        import time

        kernel32 = ctypes.windll.kernel32

        def snapshot() -> tuple[int, int, int]:
            idle = ctypes.c_ulonglong()
            kernel = ctypes.c_ulonglong()
            user = ctypes.c_ulonglong()
            if not kernel32.GetSystemTimes(
                ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
            ):
                raise OSError("GetSystemTimes 失败")
            return idle.value, kernel.value, user.value

        idle1, kernel1, user1 = snapshot()
        time.sleep(0.2)
        idle2, kernel2, user2 = snapshot()
        total = (kernel2 - kernel1) + (user2 - user1)
        idle = idle2 - idle1
        if total > 0:
            return (total - idle) / total * 100
    return None


def _status_message() -> RawText:
    cpu = _cpu_percent()
    memory = _memory_percent()
    disk = shutil.disk_usage(Path.home())
    message = _templates.render_message(
        "状态-总览",
        {
            "CPU": f"{cpu:.0f}%" if cpu is not None else f"核心 {os.cpu_count() or 0}",
            "内存": f"{memory:.0f}%" if memory is not None else "不可用",
            "磁盘": f"{disk.used / disk.total * 100:.0f}%",
        },
    )
    if not isinstance(message, RawText):
        raise RuntimeError("状态-总览.md 必须是 kind: text")
    return replace(message, content=message.content.rstrip("\n"))


def render_status() -> str:
    return _status_message().content


async def status_reply() -> None:
    await send(await asyncio.to_thread(_status_message))


_registered = False


def setup() -> None:
    global _registered
    if _registered:
        return
    MessageHandler.command("status", block=True)(status_reply)
    MessageHandler.command("状态", block=True)(status_reply)
    _registered = True


__all__ = ["render_status", "setup", "status_reply"]

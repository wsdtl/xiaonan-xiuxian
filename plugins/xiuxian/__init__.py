"""xiuxian 组件入口。

路径由 `game.paths.default_paths()` 按固定位置直接推导，不在导入期改全局状态。
命令、组合根与页面分别由 `.env` 的 `ROUTER_MODULES` / `ROUTER_FOLDERS` 装载。
"""

from __future__ import annotations

from pathlib import Path

static_dir = Path(__file__).resolve().parent / "static"

__all__ = ["static_dir"]

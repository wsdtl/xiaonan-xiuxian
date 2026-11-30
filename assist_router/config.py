"""辅助路由的本地配置；只保留身份库路径与事件保留参数。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from launch.config import config

EVENT_RETENTION_SECONDS = 600
MAX_EVENTS = 20000


def _setting(name: str) -> str:
    return config.get(name, "") or os.getenv(name, "")


@dataclass(frozen=True)
class AssistRouterSettings:
    db_path: Path = Path(
        _setting("ASSIST_ROUTER_DB") or "database/assist_router.db"
    )

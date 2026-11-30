"""主动活动按业务截止时间等待结算。"""

import asyncio
from datetime import datetime, timezone


async def wait_until(ends_at: datetime) -> None:
    """每次醒来重新核对截止时间，避免提前结算。"""
    while (remaining := (ends_at - datetime.now(timezone.utc)).total_seconds()) > 0:
        await asyncio.sleep(remaining)

"""判据 架构-航道周期

域: 架构
规则来源: 世界/规则/航道.json 与 core/astral。
判什么: 航道周期按固定纪元定位航段, 边界与回绕不漂移。
不判什么: 观星文案与玩法数值平衡。
覆盖: COVERS 声明本文件实际执行的路径。
"""

from datetime import datetime, timedelta, timezone

from plugins.xiuxian.game.core.astral import AstralService

COVERS = (
    "plugins/xiuxian/game/core/astral/",
    "plugins/xiuxian/data/玩法/查看与工具/航道/规则/航道.json",
)
ALWAYS = False

EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_astral_cycle_boundaries(data_service):
    service = AstralService(data_service)
    status = service.initialize()
    assert status.phase_count == 6
    assert status.cycle_seconds == 604800

    first = service.current(EPOCH)
    assert first.phase.phase_id == "001"
    assert first.phase.effects["修炼效率"] == 0.55
    assert first.next_phase.phase_id == "002"

    second = service.current(EPOCH + timedelta(seconds=100800))
    assert second.phase.phase_id == "002"
    assert second.phase.effects["修炼效率"] == 2.0
    assert (second.ends_at - second.started_at).total_seconds() == 100800

    wrapped = service.current(EPOCH + timedelta(seconds=604800))
    assert wrapped.phase.phase_id == "001"
    assert wrapped.cycle_index == 1

    last = service.current(EPOCH + timedelta(seconds=100800 * 5 + 1))
    assert last.phase.phase_id == "006"
    assert last.next_phase.phase_id == "001"

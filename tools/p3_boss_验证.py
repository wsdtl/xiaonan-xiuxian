"""实机验证 P3 两个疑点：满编集火行动力平衡 + 天灾档磨血时长。

用法（必须在仓库根、测试模式下运行，复用 conftest 的隔离）：
    GAME_TEST_MODE=1 GAME_TEST_SCOPE=all .venv/Scripts/python.exe -X utf8 tools/p3_boss_验证.py

不经过数据库造角色，直接构造 CombatantSpec：
- 玩家侧：满编 3 玩家 + 3 道侣（满级 100 面板）
- Boss 侧：复用周本 boss() 逻辑生成 300 级天灾炎帝萧炎
跑一场真实战斗（action_limit=2400），输出胜负/行动数/双方血量/磨血轮数。
"""

from __future__ import annotations

import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_COMPONENT_ROOT = ROOT / "plugins" / "xiuxian"

# 必须在任何 game/launch 模块 import 之前强制覆盖 .env 里的正式库路径。
_TMP_ROOT = ROOT / "_输出" / "临时"
_TMP_ROOT.mkdir(parents=True, exist_ok=True)
os.environ["GAME_TEST_MODE"] = "1"
os.environ["DATABASE_PATH"] = str(_TMP_ROOT / "p3_game.db")
os.environ["RUNTIME_LOG_DATABASE_PATH"] = str(_TMP_ROOT / "p3_runtime_log.db")

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(_COMPONENT_ROOT))

from launch.paths import set_static_dir

set_static_dir(_COMPONENT_ROOT / "static")

import plugins.xiuxian.game as game
from plugins.xiuxian.game import app
from plugins.xiuxian.game.config import is_protected_save
from plugins.xiuxian.game.core.data import JsonDataService
from plugins.xiuxian.game.core.combat import (
    CombatantSpec,
    CombatGroupSpec,
    CombatRequest,
    CombatReportSpec,
)


def _build_services():
    # 沿用 conftest 的隔离手法：import 后把 game.config 与 app 两处引用换成临时库。
    from dataclasses import replace

    _TMP_ROOT2 = ROOT / "_输出" / "临时"
    _TMP_ROOT2.mkdir(parents=True, exist_ok=True)
    original = game.config.game_config
    isolated = replace(
        original,
        database=replace(original.database, path=_TMP_ROOT2 / "p3_game.db"),
        runtime_log=replace(original.runtime_log, path=_TMP_ROOT2 / "p3_runtime_log.db"),
    )
    game.config.game_config = isolated
    app.game_config = isolated
    assert not is_protected_save(isolated.database.path)
    assert not is_protected_save(isolated.runtime_log.path)

    data_service = JsonDataService(_COMPONENT_ROOT / "data")
    data_service.initialize()
    services = app.build_game_services(data_dir=_COMPONENT_ROOT / "data")
    return services


def _make_player(spec_id: str, name: str, group_id: str) -> CombatantSpec:
    """满级玩家面板：攻击派生 ~95、血气 ~1602、神魂 ~1602、精神 ~1281。

    属性口径与项目记忆一致（等级 99 次成长 + 突破丹 1254 永久）。这里用
    「纯属性面板」构造，攻击由 力量×attack_ratio 派生，不展开完整构筑。
    """

    # 力量 83.6（突破丹累计）+ 攻魂系数 0.6 → 攻击约 95 的构成：
    # 力量满级 = 25(默认) + 0.5*99 + 83.6(突破丹) ≈ 158；attack_ratio 0.6 → 攻击 94.8
    strength = 25 + 0.5 * 99 + 83.6  # ≈ 158.1
    attributes = {
        "血气上限": 1602.0,
        "神魂上限": 1602.0,
        "精神上限": 1281.0,
        "力量": strength,
        "防御": 260.0,  # 等级99 + 突破丹125 + 功法被动36 的永久上限
        "速度": 100.0,
        "暴击率": 0.0,
        "暴击伤害": 0.0,
        "命中": 100.0,
        "闪避": 0.0,
    }
    return CombatantSpec(
        id=spec_id,
        name=name,
        attributes=attributes,
        level=100,
        combatant_type="修士",
        attack_ratio=0.6,  # 攻魂系数 攻击 0.6
        soul_ratio=0.6,
        health=1602.0,
        spirit=1281.0,
        soul=1602.0,
        owner_id=spec_id,
        controller_id=spec_id,
        combat_group_id=group_id,
        group_role="主战者",
        counts_for_victory=True,
    )


def _make_companion(spec_id: str, name: str, group_id: str) -> CombatantSpec:
    """道侣：与玩家同量级满级面板（道侣是完整战斗单位）。"""

    strength = 25 + 0.5 * 99 + 83.6
    attributes = {
        "血气上限": 1602.0,
        "神魂上限": 1602.0,
        "精神上限": 1281.0,
        "力量": strength,
        "防御": 260.0,
        "速度": 100.0,
        "暴击率": 0.0,
        "暴击伤害": 0.0,
        "命中": 100.0,
        "闪避": 0.0,
    }
    return CombatantSpec(
        id=spec_id,
        name=name,
        attributes=attributes,
        level=100,
        combatant_type="修士",
        attack_ratio=0.6,
        soul_ratio=0.6,
        health=1602.0,
        spirit=1281.0,
        soul=1602.0,
        owner_id=spec_id,
        controller_id=spec_id,
        combat_group_id=group_id,
        group_role="道侣",
        counts_for_victory=True,
    )


def main() -> int:
    services = _build_services()
    combat = services.core.combat
    zhouben = services.features.zhouben

    # 周本 EV0001 是关闭的，但 boss() 不依赖开放状态，直接取事件对象。
    # 事件列表从 _events 里拿（load_event 已装载）。
    event = next(e for e in zhouben._events if e.id == "EV0001")
    challenge = event.challenges["天灾"]
    print(f"=== 周本 {event.name} · 天灾档 · Boss 等级 {challenge.level} ===")

    # 用真实 boss() 逻辑生成天灾 Boss（300 级）
    seed = 20261206
    boss = zhouben.boss(event, challenge, seed)
    print(f"Boss 面板：血气 {boss.attributes.get('血气上限')}, "
          f"力量 {boss.attributes.get('力量')}, 防御 {boss.attributes.get('防御')}, "
          f"速度 {boss.attributes.get('速度')}")

    # 满编 3 玩家 + 3 道侣
    left_team = []
    left_groups = []
    for i in range(3):
        gid = f"玩家编组:{i}"
        player = _make_player(f"player:{i}", f"玩家{i+1}", gid)
        companion = _make_companion(f"companion:{i}", f"道侣{i+1}", gid)
        left_team.extend([player, companion])
        left_groups.append(
            CombatGroupSpec(gid, (player.id, companion.id), (player.id,))
        )

    request = CombatRequest(
        left_team=tuple(left_team),
        right_team=(boss,),
        seed=seed,
        action_limit=2400,
        left_groups=tuple(left_groups),
        report=CombatReportSpec(scene=event.name),
    )

    print(f"\n=== 开始战斗：{len(left_team)} 单位（3玩家+3道侣） vs 1 天灾 Boss ===")
    t0 = time.perf_counter()
    result = combat._execute_sync(request)
    elapsed = time.perf_counter() - t0

    print(f"胜负：{result.winner_side}（left=玩家胜 / right=Boss胜 / None=平局）")
    print(f"行动数：{result.actions}")
    print(f"总事件数：{result.total_event_count}")
    print(f"模拟耗时：{elapsed:.3f} 秒")

    print("\n--- 玩家侧结果 ---")
    for r in result.left_results:
        print(f"  {r.name}: 血气 {r.health:.0f}/{r.health_max:.0f}, "
              f"神魂 {r.soul:.0f}/{r.soul_max:.0f}, 存活 {r.alive}")

    print("--- Boss 侧结果 ---")
    for r in result.right_results:
        print(f"  {r.name}: 血气 {r.health:.0f}/{r.health_max:.0f}, "
              f"神魂 {r.soul:.0f}/{r.soul_max:.0f}, 存活 {r.alive}")

    # 从事件轨迹统计双方造成/受到的伤害，量化输出差。
    # 注意：事件 source/target 字段是「名字」，不是 id。
    boss_result = result.right_results[0]
    left_names = {r.name for r in result.left_results}
    boss_name = boss_result.name
    left_damage = 0.0
    boss_damage = 0.0
    left_hits = 0
    boss_hits = 0
    for ev in result.events:
        if ev.kind == "造成伤害后":
            amount = abs(float(ev.values.get("实际伤害") or ev.amount or 0.0))
            if amount <= 0:
                continue
            if ev.source in left_names:
                left_damage += amount
                left_hits += 1
            elif ev.source == boss_name:
                boss_damage += amount
                boss_hits += 1
    print(f"\n--- 伤害统计（按事件轨迹） ---")
    print(f"玩家侧累计输出：{left_damage:.0f}（{left_hits} 段）")
    print(f"Boss 累计输出：{boss_damage:.0f}（{boss_hits} 段）")
    if left_hits:
        print(f"玩家单段均伤：{left_damage/left_hits:.1f}")
    if boss_hits:
        print(f"Boss 单段均伤：{boss_damage/boss_hits:.1f}")
    boss_max = boss_result.health_max
    if boss_max > 0:
        print(f"\nBoss 总血量 {boss_max:.0f}；玩家累计输出 {left_damage:.0f} "
              f"（击杀进度 {left_damage/boss_max*100:.0f}%）")

    services.core.database.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

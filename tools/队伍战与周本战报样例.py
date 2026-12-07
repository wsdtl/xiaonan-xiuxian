"""生成「3v3 队伍战」与「10vsBoss 周本战」两份满配战报样例（供 web 战报显示器对接）。

用法（必须在仓库根、测试模式下运行）：
    GAME_TEST_MODE=1 GAME_TEST_SCOPE=all python -X utf8 tools/队伍战与周本战报样例.py

复用 tools/宗门战战报样例.py 的满配构造逻辑，不经过数据库造角色存档：
- 队伍战：每边 3 玩家 + 3 道侣 = 6 单位，两边共 12 单位（队伍系统上限）
- 周本战：左方 5 玩家 + 5 道侣 = 10 单位 vs 右方炎帝萧炎 Boss（周本天灾档）
- 满配构筑：功法（主动/应对/变身）+ 真意（监听）+ 武器兵势 + 阵法
- 战场环境用「熔岩谷 610035」（5 阶段、持续伤害、减疗、推条、监听）
- 自动吃药（auto_medicine + inventory）
跑两场真实战斗，产出 build_report_animation 的 animation JSON 存到 _输出。
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_COMPONENT_ROOT = ROOT / "plugins" / "xiuxian"

# 必须在任何 game/launch 模块 import 之前强制覆盖正式库路径。
_TMP_ROOT = ROOT / "_输出" / "临时"
_TMP_ROOT.mkdir(parents=True, exist_ok=True)
os.environ["GAME_TEST_MODE"] = "1"
os.environ["DATABASE_PATH"] = str(_TMP_ROOT / "duiwuzhan_sample.db")
os.environ["RUNTIME_LOG_DATABASE_PATH"] = str(_TMP_ROOT / "duiwuzhan_sample_runtime.db")

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(_COMPONENT_ROOT))

from launch.paths import set_static_dir

set_static_dir(_COMPONENT_ROOT / "static")

import plugins.xiuxian.game as game
from plugins.xiuxian.game import app
from plugins.xiuxian.game.config import is_protected_save
from plugins.xiuxian.game.core.data import JsonDataService
from plugins.xiuxian.game.core.combat import (
    CombatBuildRef,
    CombatFieldSpec,
    CombatFormationSpec,
    CombatGroupSpec,
    CombatRequest,
    CombatReportSpec,
    CombatantSpec,
)

# 复用宗门战样例脚本的构造器，避免重复实现。
from tools.宗门战战报样例 import _make_combatant, _rich_entities, _build_services


def _make_team(services, side_offset: int, count: int, gongfa, zhenyi, weapons, formations):
    """构造一方 count 个玩家 + count 个道侣的满配队伍，返回 (team, groups, formations)。"""
    team: list[CombatantSpec] = []
    groups: list[CombatGroupSpec] = []
    fms: list[CombatFormationSpec] = []
    for i in range(count):
        idx = side_offset + i
        gid = f"玩家编组:{idx}"
        tech = [gongfa[(idx * 3 + j) % len(gongfa)][0] for j in range(3)]
        intent = [zhenyi[(idx * 2 + j) % len(zhenyi)][0] for j in range(2)]
        weapon = weapons[idx % len(weapons)]

        player = _make_combatant(
            services, f"player:{idx}", f"玩家{idx+1}", gid, "主战者", "",
            tech, intent, weapon,
        )
        companion = _make_combatant(
            services, f"companion:{idx}", f"道侣{idx+1}", gid, "道侣", "",
            tech, intent, weapons[(idx + 7) % len(weapons)],
        )
        team.extend([player, companion])
        groups.append(CombatGroupSpec(gid, (player.id, companion.id), (player.id,)))
        fms.append(
            CombatFormationSpec(
                formation_id=formations[idx % len(formations)],
                grade="黄品",
                position=0,
                owner_group=gid,
            )
        )
    return team, groups, fms


def _run_and_dump(services, combat, request, label: str, out_name: str):
    print(f"\n=== 开始 {label} ===")
    t0 = time.perf_counter()
    result = combat._execute_sync(request)
    elapsed = time.perf_counter() - t0
    print(f"胜负：{result.winner_side}  行动数：{result.actions}  总事件：{result.total_event_count}  耗时 {elapsed:.2f}s")

    anim = combat.build_report_animation(result.report)
    out = ROOT / "_输出" / out_name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(anim, ensure_ascii=False, indent=2), encoding="utf-8")

    from collections import Counter
    kinds = Counter(e.get("type", "?") for e in anim["events"])
    print(f"动画事件 {len(anim['events'])} 条，type 分布：")
    for k, c in sorted(kinds.items()):
        print(f"  {k}: {c}")
    # 空 text / 字段平铺 校验
    bad = [e for e in anim["events"] if e.get("type") != "status_sync" and not str(e.get("text", "")).strip()]
    flat = [e.get("text", "") for e in anim["events"]
            if "：" in str(e.get("text", "")) and (" · " in str(e.get("text", "")) or str(e.get("text", "")).count("：") >= 2)]
    print(f"非 status_sync 空 text：{len(bad)}，字段平铺：{len(flat)}")
    print(f"样例已写入：{out}")
    return anim


def main() -> int:
    services = _build_services()
    combat = services.core.combat
    data = services.core.data
    zhouben = services.features.zhouben

    gongfa = _rich_entities(services, "功法", 30)
    zhenyi = _rich_entities(services, "真意", 20)
    formations = list(data.entities("阵法").keys())
    weapons = list(data.entities("武器").keys())
    print(f"数据源：功法 {len(gongfa)} 张、真意 {len(zhenyi)} 张、阵法 {len(formations)} 个、武器 {len(weapons)} 把")

    field = CombatFieldSpec(environment_id="610035", scene="熔岩谷", origin="秘境")

    # ===== 1. 3v3 队伍战（6 vs 6 单位）=====
    left_team, left_groups, left_fms = _make_team(services, 0, 3, gongfa, zhenyi, weapons, formations)
    right_team, right_groups, right_fms = _make_team(services, 3, 3, gongfa, zhenyi, weapons, formations)
    req_team = CombatRequest(
        left_team=tuple(left_team),
        right_team=tuple(right_team),
        seed=20261207,
        action_limit=2400,
        left_groups=tuple(left_groups),
        right_groups=tuple(right_groups),
        left_formations=tuple(left_fms),
        right_formations=tuple(right_fms),
        field=field,
        report=CombatReportSpec(scene="熔岩谷"),
    )
    _run_and_dump(services, combat, req_team, "3v3 队伍战（6 vs 6 单位）", "队伍战战报样例.json")

    # ===== 2. 10 vs Boss（5 玩家 + 5 道侣 vs 炎帝萧炎）=====
    event = next(e for e in zhouben._events if e.id == "EV0001")
    challenge = event.challenges["天灾"]
    boss = zhouben.boss(event, challenge, 20261207)

    party, groups, fms = _make_team(services, 30, 5, gongfa, zhenyi, weapons, formations)
    req_boss = CombatRequest(
        left_team=tuple(party),
        right_team=(boss,),
        seed=20261207,
        action_limit=2400,
        left_groups=tuple(groups),
        left_formations=tuple(fms),
        field=field,
        report=CombatReportSpec(scene=event.name),
    )
    _run_and_dump(services, combat, req_boss, "10 vs Boss（5 玩家 + 5 道侣 vs 炎帝萧炎·天灾）", "周本战战报样例.json")

    services.core.database.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

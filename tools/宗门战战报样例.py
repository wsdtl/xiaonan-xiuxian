"""生成 15v15 宗门战满配战报样例（供 web 战报显示器对接开发）。

用法（必须在仓库根、测试模式下运行）：
    GAME_TEST_MODE=1 GAME_TEST_SCOPE=all python -X utf8 tools/宗门战战报样例.py
    python -X utf8 tools/宗门战战报样例.py --no-formations  # 另存同阵容、同种子的无阵法回放

不经过数据库造角色存档，直接构造满配 CombatantSpec：
- 人物用 55 个真实道侣（500001~500055），随机重复 5 个凑 60 个
- 前 30 个「主战化」（用真实道侣构筑出战），后 30 个保持道侣身份
- 每边 15 主战 + 15 道侣 = 30 单位，两边共 60 单位（宗门战规模上限）
- 满配构筑来自道侣的「构筑」文件（功法 + 真意 + 武器兵势），阵法全配
- 战场环境用「熔岩谷 610035」（5 阶段、持续伤害、减疗、推条、监听）
- 自动吃药（auto_medicine + inventory）
跑一场真实战斗，产出 build_report_animation 的 animation JSON 存到 _输出。

这是「效果和人物最多」的真实战报样例，事件覆盖：伤害/恢复/状态/阵法/环境/丹药/变身等。
"""

from __future__ import annotations

import argparse
from dataclasses import replace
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
os.environ["DATABASE_PATH"] = str(_TMP_ROOT / "zongmenzhan_sample.db")
os.environ["RUNTIME_LOG_DATABASE_PATH"] = str(_TMP_ROOT / "zongmenzhan_sample_runtime.db")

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
    CombatMedicineSpec,
    CombatRequest,
    CombatReportSpec,
    CombatantSpec,
)

# 满配数据源（content_id 清单，从真实数据读取）。
def _rich_entities(services, section: str, top: int) -> list[tuple[str, str]]:
    """按「效果能力类型数量」取最丰富的 content_id（编号, 名称）。"""
    def ability_types(node):
        types = set()
        if isinstance(node, dict):
            if "能力" in node:
                types.add(node["能力"])
            for v in node.values():
                types |= ability_types(v)
        elif isinstance(node, list):
            for v in node:
                types |= ability_types(v)
        return types

    rows = []
    for cid, entity in services.core.data.entities(section).items():
        node = entity["效果"]
        rows.append((len(ability_types(node)), cid, str(entity.get("名称", cid))))
    rows.sort(reverse=True)
    return [(cid, name) for _, cid, name in rows[:top]]


def _make_combatant(
    services,
    spec_id: str,
    name: str,
    group_id: str,
    role: str,
    content_id: str,
    techniques: list[str],
    intents: list[str],
    weapon_id: str,
    level: int = 100,
) -> CombatantSpec:
    """构造一个满配单位：功法 + 真意 build 引用 + 武器攻魂系数 + 满级面板。

    属性口径沿用项目记忆：等级 99 次成长 + 突破丹累计，防御永久上限约 260。
    """
    data = services.core.data
    weapon = data.entity("武器", weapon_id)
    coefficients = weapon.get("攻魂系数") or {"攻击": 0.6, "神识": 0.6}
    attack_ratio = float(coefficients.get("攻击", 0.6))
    soul_ratio = float(coefficients.get("神识", 0.6))

    # 武器「效果」直接加到属性上（与 character.combatant 装配一致）。
    attributes: dict[str, float] = {
        "血气上限": 1602.0,
        "神魂上限": 1602.0,
        "精神上限": 1281.0,
        "力量": 158.1,
        "防御": 260.0,
        "速度": 100.0,
        "暴击率": 0.0,
        "暴击伤害": 0.0,
        "命中": 100.0,
        "闪避": 0.0,
    }
    for key, value in (weapon.get("效果") or {}).items():
        attributes[str(key)] = float(attributes.get(str(key), 0.0)) + float(value)

    build: list[CombatBuildRef] = []
    for index, cid in enumerate(techniques, start=1):
        build.append(
            CombatBuildRef(
                section="功法",
                content_id=cid,
                instance_id=f"{spec_id}:功法:{index}",
                born_order=index,
                grade_multiplier=1.0,
            )
        )
    for index, cid in enumerate(intents, start=1):
        build.append(
            CombatBuildRef(
                section="真意",
                content_id=cid,
                instance_id=f"{spec_id}:真意:{index}",
                born_order=index,
                grade_multiplier=1.0,
            )
        )

    return CombatantSpec(
        id=spec_id,
        name=name,
        content_id=content_id,
        attributes=attributes,
        level=level,
        combatant_type="修士",
        attack_ratio=attack_ratio,
        soul_ratio=soul_ratio,
        build=tuple(build),
        health=1602.0,
        spirit=1281.0,
        soul=1602.0,
        owner_id=spec_id.split(":")[0] if ":" in spec_id else spec_id,
        controller_id=spec_id,
        combat_group_id=group_id,
        group_role=role,
        counts_for_victory=True,
        auto_medicine=True,
        medicine_threshold=0.5,
        inventory={"恢复丹": 3},
        five_elements={"土": 40, "火": 20, "木": 20, "金": 10, "水": 10},
    )


def _companion_build(services, dao_id: str) -> tuple[str, list[str], list[str], str]:
    """读一个道侣的真实构筑：名称 + 功法清单 + 真意清单 + 武器 id。

    道侣 JSON 的 `构筑` 字段指向 `战斗/内容/构筑/{构筑}-*.json`，里面列了
    `功法`/`真意`/`武器` 的 content_id 清单，这就是满配数据源（不用虚构随机）。
    """
    data = services.core.data
    dao = data.entity("道侣", dao_id)
    name = str(dao.get("名称", dao_id))
    build_id = str(dao.get("构筑") or "")
    build_entity = data.entity("构筑", build_id)
    techniques = [str(cid) for cid in (build_entity.get("功法") or [])]
    intents = [str(cid) for cid in (build_entity.get("真意") or [])]
    weapon_id = str(build_entity.get("武器") or "")
    return name, techniques, intents, weapon_id


def _build_services():
    from dataclasses import replace

    original = game.config.game_config
    isolated = replace(
        original,
        database=replace(original.database, path=_TMP_ROOT / "zongmenzhan_sample.db"),
        runtime_log=replace(
            original.runtime_log, path=_TMP_ROOT / "zongmenzhan_sample_runtime.db"
        ),
    )
    game.config.game_config = isolated
    app.game_config = isolated
    assert not is_protected_save(isolated.database.path)
    assert not is_protected_save(isolated.runtime_log.path)

    data_service = JsonDataService(_COMPONENT_ROOT / "data")
    data_service.initialize()
    services = app.build_game_services(data_dir=_COMPONENT_ROOT / "data")
    return services


def main() -> int:
    parser = argparse.ArgumentParser(description="生成宗门战回放样例")
    parser.add_argument("--no-formations", action="store_true", help="双方均不部署阵法")
    parser.add_argument("--medicine", action="store_true", help="另存包含真实自动服丹的演出样例")
    args = parser.parse_args()
    services = _build_services()
    combat = services.core.combat
    data = services.core.data

    # 数据源：55 个真实道侣（500001~500055），随机重复 5 个凑成 60 个人物。
    # 全部阵法。
    import random as _random
    _rng = _random.Random(20261207)
    formations = list(data.entities("阵法").keys())
    dao_ids = sorted(data.entities("道侣").keys())
    extra = _rng.sample(dao_ids, 5)  # 随机重复 5 个，凑 60
    roster = dao_ids + extra  # 60 个人物素材
    _rng.shuffle(roster)
    print(f"数据源：道侣 {len(dao_ids)} 个（随机重复 {sorted(extra)}）、阵法 {len(formations)} 个")
    print(f"人物 60 个：前 30 主战化（用真实构筑）、后 30 保持道侣身份")

    # 60 单位：左 15 主战 + 15 道侣，右 15 主战 + 15 道侣。
    left_team: list[CombatantSpec] = []
    right_team: list[CombatantSpec] = []
    left_groups: list[CombatGroupSpec] = []
    right_groups: list[CombatGroupSpec] = []
    left_formations: list[CombatFormationSpec] = []
    right_formations: list[CombatFormationSpec] = []

    # 前 30 个当「主战」（玩家化：用真实道侣构筑出战），后 30 个当「道侣」。
    # 每边 15 组：每组 = 1 主战 + 1 道侣。
    for slot in range(15):
        # 左方：主战 = roster[slot]，道侣 = roster[30 + slot]
        left_main_name, left_main_tech, left_main_intent, left_main_weapon = \
            _companion_build(services, roster[slot])
        left_comp_name, left_comp_tech, left_comp_intent, left_comp_weapon = \
            _companion_build(services, roster[30 + slot])
        left_gid = f"玩家编组:{slot}"

        left_main = _make_combatant(
            services, f"player:{slot}", left_main_name, left_gid, "主战者", "",
            left_main_tech, left_main_intent, left_main_weapon,
        )
        left_comp = _make_combatant(
            services, f"companion:{slot}", left_comp_name, left_gid, "道侣", "",
            left_comp_tech, left_comp_intent, left_comp_weapon,
        )
        left_team.extend([left_main, left_comp])
        left_groups.append(CombatGroupSpec(left_gid, (left_main.id, left_comp.id), (left_main.id,)))
        left_formations.append(
            CombatFormationSpec(
                formation_id=formations[slot % len(formations)],
                grade="黄品",
                position=0,
                owner_group=left_gid,
            )
        )

    for slot in range(15, 30):
        # 右方：主战 = roster[slot]，道侣 = roster[30 + slot]
        right_main_name, right_main_tech, right_main_intent, right_main_weapon = \
            _companion_build(services, roster[slot])
        right_comp_name, right_comp_tech, right_comp_intent, right_comp_weapon = \
            _companion_build(services, roster[30 + slot])
        right_gid = f"玩家编组:{slot}"

        right_main = _make_combatant(
            services, f"player:{slot}", right_main_name, right_gid, "主战者", "",
            right_main_tech, right_main_intent, right_main_weapon,
        )
        right_comp = _make_combatant(
            services, f"companion:{slot}", right_comp_name, right_gid, "道侣", "",
            right_comp_tech, right_comp_intent, right_comp_weapon,
        )
        right_team.extend([right_main, right_comp])
        right_groups.append(CombatGroupSpec(right_gid, (right_main.id, right_comp.id), (right_main.id,)))
        right_formations.append(
            CombatFormationSpec(
                formation_id=formations[slot % len(formations)],
                grade="黄品",
                position=0,
                owner_group=right_gid,
            )
        )

    medicines = ()
    if args.medicine:
        item = services.core.data.entity("丹药", "100004")
        percent = float(item["效果"]["恢复百分比"])
        medicines = (CombatMedicineSpec("100004", "100004", "01", {"血气": percent, "神魂": percent}),)
        # 只调整样例初始资源，实扣药与恢复由正式战斗路径执行。
        left_team[0] = replace(left_team[0], health=730, soul=730, inventory={"100004": 1})
    request = CombatRequest(
        medicine_definitions=medicines,
        medicine_selection_strategy="缺口优先" if medicines else "",
        left_team=tuple(left_team),
        right_team=tuple(right_team),
        seed=20261207,
        action_limit=2400,
        left_groups=tuple(left_groups),
        right_groups=tuple(right_groups),
        left_formations=() if args.no_formations else tuple(left_formations),
        right_formations=() if args.no_formations else tuple(right_formations),
        field=CombatFieldSpec(environment_id="610035", origin="秘境"),
        report=CombatReportSpec(),
    )

    print(f"\n=== 开始 15v15 宗门战：{len(left_team)} vs {len(right_team)} 单位 ===")
    t0 = time.perf_counter()
    result = combat._execute_sync(request)
    elapsed = time.perf_counter() - t0
    print(f"胜负：{result.winner_side}  行动数：{result.actions}  总事件：{result.total_event_count}  耗时 {elapsed:.2f}s")

    # 产出 animation JSON。
    report = result.report
    anim = combat.build_report_animation(report)
    name = "宗门战" + ("无阵法" if args.no_formations else "") + ("服丹" if args.medicine else "") + "战报样例.json"
    out = ROOT / "_输出" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(anim, ensure_ascii=False, indent=2), encoding="utf-8")

    # 统计事件类型分布，验证覆盖。
    from collections import Counter
    kinds = Counter(e.get("type", "?") for e in anim["events"])
    print(f"\n动画事件 {len(anim['events'])} 条，type 分布：")
    for k, c in sorted(kinds.items()):
        print(f"  {k}: {c}")
    print(f"\n样例已写入：{out}")
    services.core.database.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

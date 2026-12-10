"""生成满级测试库：60 个 100 级（渡劫）玩家，各配 1 个道侣。

直接写独立的测试库（不碰正式 game.db），供战报等测试用。

用法：
    .venv\\Scripts\\python.exe -X utf8 tools/测试库/生成测试库.py
"""

from __future__ import annotations

import json
import random
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
DB_PATH = TEST_DIR / "测试库.db"
DATA_ROOT = TEST_DIR.parents[1] / "plugins" / "xiuxian" / "data"

PLAYER_COUNT = 60
REALM_MAX = "510020"      # 渡劫：96~100 级
LEVEL_MAX = 100

# 每级成长（修士修炼.等级成长.每级），100 级 = 1 级 + 每级 × 99。
PER_LEVEL = {
    "力量": 0.5,
    "血气上限": 2.5,
    "神魂上限": 2.5,
    "精神上限": 6.0,
    "防御": 1.0,
}
LEVELS_GAINED = LEVEL_MAX - 1  # 升了 99 级


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def state_entry(value: dict) -> dict:
    """把状态值包成 player_state 里的条目 {updated_at, value, version}。"""
    return {"updated_at": iso_now(), "value": value, "version": 1}


def base_attributes() -> dict:
    """1 级初始属性口径（照真实 1 级样本的字段名单与初始值）。"""
    return {
        "伤害减免": 0,
        "伤害加成": 100,
        "全能吸血率": 0,
        "冷却缩减": 0,
        "力量": 5.0,
        "反伤率": 0,
        "反击率": 0,
        "受疗加成": 100,
        "受盾加成": 100,
        "吸血率": 0,
        "命中率": 100,
        "技能威力": 100,
        "抗暴率": 0,
        "护盾上限": 0,
        "护盾加成": 100,
        "护盾强度": 100,
        "控制命中率": 0,
        "控制抵抗率": 0,
        "攻击": 25,
        "普通攻击威力": 100,
        "暴击伤害": 150,
        "暴击伤害减免": 0,
        "暴击率": 0,
        "格挡减伤": 0,
        "格挡率": 0,
        "比例穿透": 0,
        "治疗加成": 100,
        "治疗效果": 100,
        "破格率": 0,
        "神识": 0,
        "神魂上限": 100.0,
        "神魂吸血率": 0,
        "精神上限": 100.0,
        "精神消耗修正": 0,
        "血气上限": 100.0,
        "连击伤害": 100,
        "连击率": 0,
        "速度": 100,
        "闪避率": 0,
        "防御": 0.0,
        "韧性": 0,
    }


def max_attributes() -> dict:
    """100 级属性 = 1 级基础 + 每级成长 × 99（攻击/速度等「另计」项不变）。"""
    attrs = base_attributes()
    for name, per in PER_LEVEL.items():
        base = attrs[name]
        attrs[name] = round(base + per * LEVELS_GAINED, 2)
    return attrs


def character_main(*, name: str, gender: str, race: str = "人族") -> dict:
    attrs = max_attributes()
    blood = attrs["血气上限"]
    soul = attrs["神魂上限"]
    spirit = attrs["精神上限"]
    return {
        "五行根性": {"土": 10.0, "木": 25.0, "水": 10.0, "火": 45.0, "金": 10.0},
        "修行日数": 100,
        "境界": REALM_MAX,
        "姓名": name,
        "宗门贡献": 0,
        "属性": attrs,
        "已兑换码": [],
        "待战战丹": None,
        "性别": gender,
        "最近修行日": datetime.now().strftime("%Y-%m-%d"),
        "种族": race,
        "突破记录": [],
        "等级": LEVEL_MAX,
        "经验": 0,
        "自动用药": True,
        "角色类型": "修士",
        "诞生": iso_now(),
        "资源": {"神魂": soul, "精神": spirit, "血气": blood},
    }


def cultivation_main() -> dict:
    return {"功法": [None] * 6, "真意": [None] * 6}


def player_state_main() -> dict:
    return {
        "控制": {"上下文": {}, "状态编号": "520008"},
        "行为": {"上下文": {}, "状态编号": "520001"},
        "队伍": {"上下文": {}, "状态编号": "520006"},
    }


def bloodline_dna() -> dict:
    return {"DNA": str(random.randint(10**11, 10**12 - 1))}


def companion_relation_value() -> dict:
    return {"当前好感": 100, "赠礼累计": {}}


def companion_active_value(companion_id: str) -> dict:
    # 字段名按 companion.active() 的校验：只允许「道侣编号」。
    return {"道侣编号": companion_id}


def companion_instance_value(*, companion_id: str, name: str, gender: str, weapon: dict) -> dict:
    """道侣培养实例（12 字段，照 companion._instance_value 的结构）。"""
    attrs = max_attributes()
    blood = attrs["血气上限"]
    soul = attrs["神魂上限"]
    spirit = attrs["精神上限"]
    return {
        "性别": gender,
        "境界": REALM_MAX,
        "等级": LEVEL_MAX,
        "经验": 0,
        "属性": attrs,
        "五行根性": {"土": 10.0, "木": 25.0, "水": 10.0, "火": 45.0, "金": 10.0},
        "修行槽": {"功法": [], "真意": []},
        "武器": weapon,
        "突破记录": [],
        "资源": {"神魂": soul, "精神": spirit, "血气": blood},
        "自动用药": True,
        "待战战丹": None,
    }


def build_player_state_json(*, name: str, gender: str, companion_id: str, companion_name: str, companion_gender: str) -> dict:
    sj: dict[str, dict] = {}
    sj["bloodline_dna/main"] = state_entry(bloodline_dna())
    sj["character/main"] = state_entry(character_main(name=name, gender=gender))
    sj["cultivation/main"] = state_entry(cultivation_main())
    sj["player_state/main"] = state_entry(player_state_main())
    sj[f"companion_relation/{companion_id}"] = state_entry(companion_relation_value())
    sj[f"companion_active/main"] = state_entry(companion_active_value(companion_id))
    # 道侣武器：用模板默认武器（710001 赤手空拳）
    weapon = {"编号": "710001", "名称": "赤手空拳", "等级": 1, "经验": 0, "器阶": "凡器", "器律": []}
    sj[f"companion_instance/{companion_id}"] = state_entry(
        companion_instance_value(
            companion_id=companion_id, name=companion_name, gender=companion_gender, weapon=weapon
        )
    )
    return sj


def load_companions() -> list[tuple[str, str, str]]:
    """读世界数据里的道侣模板，返回 (编号, 名称, 性别) 列表。"""
    result: list[tuple[str, str, str]] = []
    for f in sorted(DATA_ROOT.rglob("*.json")):
        if "道侣" not in str(f):
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        bid = str(d.get("编号") or "")
        if bid.startswith("5000") and len(bid) == 6:
            result.append((bid, str(d.get("名称") or bid), str(d.get("性别") or "男")))
    # 去重（同名编号只取一次），按编号排序
    seen: set[str] = set()
    out: list[tuple[str, str, str]] = []
    for bid, name, g in result:
        if bid in seen:
            continue
        seen.add(bid)
        out.append((bid, name, g))
    out.sort(key=lambda x: x[0])
    return out


def main() -> None:
    companions = load_companions()
    if not companions:
        raise SystemExit("未读到任何道侣模板，请检查 data/世界 目录")
    print(f"读到道侣模板 {len(companions)} 个（{companions[0][0]}~{companions[-1][0]}）")

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE player_state (
            game_user_id TEXT PRIMARY KEY,
            state_json TEXT NOT NULL,
            version INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE player_location (
            game_user_id TEXT PRIMARY KEY,
            x INTEGER NOT NULL,
            y INTEGER NOT NULL,
            version INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )

    now = iso_now()
    rows = 0
    for i in range(PLAYER_COUNT):
        uid = f"test{i + 1:03d}"
        name = f"测试玩家{i + 1:02d}"
        gender = "男" if i % 2 == 0 else "女"
        cb_id, cb_name, cb_gender = companions[i % len(companions)]
        sj = build_player_state_json(
            name=name, gender=gender,
            companion_id=cb_id, companion_name=cb_name, companion_gender=cb_gender,
        )
        conn.execute(
            "INSERT INTO player_state (game_user_id, state_json, version, updated_at) VALUES (?, ?, ?, ?)",
            (uid, json.dumps(sj, ensure_ascii=False), 1, now),
        )
        # 位置：简单排布（x/y 给个固定出生地坐标，避免全在原点堆叠）
        conn.execute(
            "INSERT INTO player_location (game_user_id, x, y, version, updated_at) VALUES (?, ?, ?, ?, ?)",
            (uid, 1000 + i % 100, 1000 + i // 100, 1, now),
        )
        rows += 1

    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM player_state").fetchone()[0]
    conn.close()
    print(f"已生成 {rows} 个玩家（+各配道侣），库文件：{DB_PATH}")
    print(f"player_state 行数：{total}")


if __name__ == "__main__":
    main()

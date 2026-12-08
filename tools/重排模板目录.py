"""把回复模板按 cmd 二级子目录重新归类（纯 git mv，父目录只作人工收纳）。

映射依据：`cmd/**/__init__.py` 里 `exit_key="分支"` / `load_branch("分支")` 的
调用点——谁渲染这个分支，它就归那个 cmd 模块所在的玩法域二级目录。共用/顶层
模板（被多个二级目录或 cmd 顶层文件调用）上提到顶层域目录。

运行（仓库根）：
    .venv/Scripts/python.exe -X utf8 tools/重排模板目录.py
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TPL = ROOT / "plugins" / "xiuxian" / "templates"

#: 前缀 → 目标目录（相对 templates）。二级目录用「域/子域」；顶层共用用「域」。
#: 手写列举，不扫描推断。
PREFIX_TO_DIR: dict[str, str] = {
    # ── 修行 ──
    "突破": "修行/人物培养",
    "装备武器": "修行/人物培养",
    "赠送武器": "修行/人物培养",
    "先天灵宝": "修行/先天灵宝",
    "灵宝谱": "修行/先天灵宝",
    "升品": "修行/升品",
    "升品方案": "修行/升品",
    "自动用药": "修行/自动用药",
    "侣药": "修行/自动用药",
    "血脉": "修行/血脉",
    "传位": "修行/血脉",
    "道侣突破": "修行/道侣培养",
    "道侣使用": "修行/道侣培养",
    # ── 关系 ──
    "赠送": "关系/赠送",
    "道侣": "关系/道侣结交",
    "交谈": "关系/道侣结交",
    "赠予": "关系/道侣结交",
    "邀约": "关系/道侣结交",
    "暂别": "关系/道侣结交",
    "队伍": "关系/队伍",
    # ── 后台入口 ──
    "天道后台": "后台入口/天道后台",
    # ── 宗门 ──
    "万珍殿": "宗门/万珍殿",
    "宗门": "宗门/宗门事务",
    "加入宗门": "宗门/宗门事务",
    "进入宗门": "宗门/宗门事务",
    "离开宗门": "宗门/宗门事务",
    "退出宗门": "宗门/宗门事务",
    "宗门同行": "宗门/宗门同行",
    "宗门战": "宗门/宗门战",
    "灵田": "宗门/灵田",
    "灵脉": "宗门/灵脉",
    "藏经阁": "宗门/藏经阁",
    "宗门炼制": "宗门",  # 丹鼎阁/演阵台/百炼堂共用，refining_reply.py 顶层
    # ── 战斗 ──
    "切磋": "战斗/切磋",
    "战报": "战斗/战报",
    # ── 查看与工具 ──
    "位置": "查看与工具/位置",
    "附近": "查看与工具/位置",
    "使用": "查看与工具/使用",
    "兑换": "查看与工具/兑换码",
    "地图": "查看与工具/地图",
    "帮助": "查看与工具/帮助",
    "灵石": "查看与工具/快捷",
    "状态": "查看与工具/快捷",
    "查看": "查看与工具/查看",
    "种族": "查看与工具/种族",
    "纳戒": "查看与工具/纳戒",
    "网页工具": "查看与工具/网页资源开关",
    "观星": "查看与工具/航道",
    "装配台": "查看与工具/装配台",
    "我的装配": "查看与工具/装配台",
    "导入装配": "查看与工具/装配台",
    "人物": "查看与工具/角色",
    "创建人物": "查看与工具/角色",
    "道侣存档": "查看与工具/角色",
    # ── 活动 ──
    "周本": "活动/周本",
    # ── 炼制 ──
    "炼丹": "炼制/炼丹",
    "炼器": "炼制/炼器",
    "炼阵": "炼制/炼阵",
    "炼制": "炼制",  # 炼丹/炼器/炼阵共用的失败页，炼制/__init__.py 顶层
    # ── 特殊地点 ──
    "易形": "特殊地点/太素坊",
    "化形": "特殊地点/太素坊",
    "生育": "特殊地点/妇产科医院",
    "求子": "特殊地点/妇产科医院",
    "洗根": "特殊地点/归元观",
    "补天": "特殊地点/裂天原",
    "夺元": "特殊地点/铜雀台",
    # ── 行动 ──
    "当地商城": "行动/交易",
    "购买": "行动/交易",
    "武器回收": "行动/天道回收",
    "托管": "行动/托管",
    "继续托管": "行动/托管",
    "取消托管": "行动/托管",
    "探险": "行动/探险",
    "去": "行动/行路",
    "闭关": "行动/闭关",
    "采集": "行动",  # 采矿/采药共用，gathering.py 顶层
    # ── 入口（cmd 顶层守卫/流程 + 通用兜底）──
    "守卫": "入口",
    "存档": "入口",
    "活动": "入口",
}


def branch_prefix(name: str) -> str:
    """模板文件名去 .md 后的「功能」前缀：最后一个「-」之前。"""
    stem = name[:-3] if name.endswith(".md") else name
    return stem.rsplit("-", 1)[0]


def main() -> int:
    files = sorted(TPL.rglob("*.md"))
    moves: list[tuple[Path, Path]] = []
    unmatched: list[Path] = []

    for path in files:
        prefix = branch_prefix(path.name)
        target_dir = PREFIX_TO_DIR.get(prefix)
        if target_dir is None:
            unmatched.append(path)
            continue
        dest = TPL / target_dir / path.name
        if dest == path:
            continue  # 已在正确位置
        moves.append((path, dest))

    if unmatched:
        print("== 未匹配前缀的文件（需人工补映射）==")
        for p in unmatched:
            print(f"  {p.relative_to(TPL)}")
        return 1

    # 建目录 + git mv
    for src, dest in moves:
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "mv", str(src), str(dest)], cwd=ROOT, check=True)

    print(f"移动完成：{len(moves)} 个文件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

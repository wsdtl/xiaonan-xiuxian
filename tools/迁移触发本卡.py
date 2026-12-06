# -*- coding: utf-8 -*-
"""把「触发本卡」旧结构的应对功法迁移为「自带效果」新结构。

解封后的新边界（builds.py `_validate_ability_scope`）：应对功法可以是纯应对
（只有应对监听、无主动技能），应对监听可直接写效果，不再强制「触发本卡」。

迁移规则（已通过李洛克 4 个应对功法验证）：
1. 删掉「触发本卡」结构的主动节点 + 触发技能节点。
2. 主动节点的 `效果` 数组搬到监听节点（合并到监听节点原有效果之后）。
3. 主动节点的 `冷却行动`/`精神消耗`/`群体目标数`/`每目标精神消耗` 搬到监听节点
   （若监听节点没有该字段）。
4. 效果里的目标范围映射：`敌方`(单体) → `事件来源`；其余（自身/事件承受者/
   敌方+选择全部/无目标）保持原样。
5. 固定属性加成节点保持不动。

只处理「1 个主动节点 + 1 个触发技能」的标准结构；主动节点内部若还嵌套
「监听事件」「触发技能」（复杂嵌套）则跳过，留给人工。
"""

import json
import glob
import os
import sys

ROOT = "plugins/xiuxian/data/战斗/内容/功法"


def remap_target(node):
    """把效果节点里「敌方」单体目标改成「事件来源」，其余保持。"""
    if isinstance(node, dict):
        tgt = node.get("目标")
        if isinstance(tgt, dict):
            rng = tgt.get("范围")
            if rng == "敌方" and not tgt.get("选择全部"):
                tgt = dict(tgt)
                tgt["范围"] = "事件来源"
                node = dict(node)
                node["目标"] = tgt
        return {k: remap_target(v) for k, v in node.items()}
    if isinstance(node, list):
        return [remap_target(v) for v in node]
    return node


def migrate_one(path):
    with open(path, encoding="utf-8") as fp:
        data = json.load(fp)

    effects = data.get("效果")
    if not isinstance(effects, list):
        return None, "无效果数组"

    active_nodes = [n for n in effects if isinstance(n, dict) and n.get("类型") in ("主动", "极主动")]
    react_nodes = [n for n in effects if isinstance(n, dict) and n.get("类型") in ("应对", "极应对")]

    # 只在「1 主动 + 1 应对监听」的触发本卡结构上迁移
    if len(active_nodes) != 1 or len(react_nodes) != 1:
        return None, f"非标准结构(主动{len(active_nodes)}/应对{len(react_nodes)})"

    active = active_nodes[0]
    react = react_nodes[0]

    # 确认应对监听里确实有「触发技能」指向本卡
    trig = [s for s in react.get("效果", []) if isinstance(s, dict) and s.get("能力") == "触发技能"]
    if not trig:
        return None, "监听无触发技能"

    # 主动节点内部若嵌套「监听事件/触发技能/切换形态」等复杂能力，谨慎起见跳过
    active_effects = active.get("效果", [])
    def _has_nested(x):
        if isinstance(x, dict):
            if x.get("能力") in ("监听事件", "触发技能"):
                return True
            return any(_has_nested(v) for v in x.values())
        if isinstance(x, list):
            return any(_has_nested(v) for v in x)
        return False
    if _has_nested(active_effects):
        return None, "主动节点嵌套监听/触发技能，跳过人工"

    # 目标映射：敌方单体 → 事件来源
    remapped = remap_target(active_effects)

    # 监听节点原有的非「触发技能」效果（保留在触发技能之前的顺序）
    keep = [s for s in react.get("效果", []) if not (isinstance(s, dict) and s.get("能力") == "触发技能")]

    # 合并：监听原有效果 + 主动效果（主动效果放后面，模拟触发技能最后执行）
    react["效果"] = keep + remapped

    # 搬冷却/精神/群体参数（监听节点没有时才搬）
    for field in ("冷却行动", "精神消耗", "群体目标数", "每目标精神消耗", "最多目标", "群体衰减"):
        if field in active and field not in react:
            react[field] = active[field]

    # 删主动节点，保留监听节点和固定属性加成
    new_effects = [n for n in effects if n is not active]
    data["效果"] = new_effects

    with open(path, "w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=2)
        fp.write("\n")
    return path, "已迁移"


def main():
    migrated = []
    skipped = []
    for d in sorted(os.listdir(ROOT)):
        for f in sorted(glob.glob(os.path.join(ROOT, d, "*.json"))):
            with open(f, encoding="utf-8") as fp:
                txt = fp.read()
            if "触发技能" not in txt:
                continue
            path, msg = migrate_one(f)
            if path:
                migrated.append((os.path.basename(path), msg))
            else:
                skipped.append((os.path.basename(f), msg))

    print(f"迁移成功: {len(migrated)} 个")
    print(f"跳过: {len(skipped)} 个")
    print()
    print("=== 跳过清单 ===")
    for name, reason in skipped:
        print(f"  {name}: {reason}")


if __name__ == "__main__":
    main()

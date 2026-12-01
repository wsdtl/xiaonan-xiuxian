"""判据 架构-包审计

域：架构
规则来源：文档/架构/包审计/README.md。
判什么：已列入审计的包必须有文档，且公开面名称在文档中可查。
不判什么：领域规则、内部实现、函数体质量。
覆盖：COVERS 声明审计文档与对应包。
"""

from __future__ import annotations

import importlib
from pathlib import Path

COVERS = (
    "文档/架构/包审计/",
    "plugins/xiuxian/game/core/action_group/",
    "plugins/xiuxian/game/core/alchemy/",
    "plugins/xiuxian/game/core/asset/",
    "plugins/xiuxian/game/core/auto_travel/",
    "plugins/xiuxian/game/core/growth/",
    "plugins/xiuxian/game/core/companion/",
    "plugins/xiuxian/game/core/activity/",
    "plugins/xiuxian/game/core/astral/",
    "plugins/xiuxian/game/core/bloodline/",
    "plugins/xiuxian/game/core/gift/",
    "plugins/xiuxian/game/core/innate_treasure/",
    "plugins/xiuxian/game/core/duel/",
    "plugins/xiuxian/game/core/enemy/",
    "plugins/xiuxian/game/core/item_catalog/",
    "plugins/xiuxian/game/core/pool/",
    "plugins/xiuxian/game/core/player_state/",
    "plugins/xiuxian/game/core/save_integrity/",
    "plugins/xiuxian/game/core/transaction_log/",
    "plugins/xiuxian/game/core/promotion/",
    "plugins/xiuxian/game/core/world/",
    "plugins/xiuxian/game/core/character/",
    "plugins/xiuxian/game/core/combat/",
    "plugins/xiuxian/game/core/database/",
    "plugins/xiuxian/game/core/data/",
    "plugins/xiuxian/game/core/exploration/",
    "plugins/xiuxian/game/core/forging/",
    "plugins/xiuxian/game/core/formation/",
    "plugins/xiuxian/game/core/hosting/",
    "plugins/xiuxian/game/core/injury/",
    "plugins/xiuxian/game/core/team/",
    "plugins/xiuxian/game/core/sect/",
    "plugins/xiuxian/game/core/sect_assets/",
    "plugins/xiuxian/game/core/sect_facilities/",
    "plugins/xiuxian/game/core/sect_library/",
    "plugins/xiuxian/game/core/sect_production/",
    "plugins/xiuxian/game/core/sect_progress/",
    "plugins/xiuxian/game/core/sect_war/",
    "plugins/xiuxian/game/core/gathering/",
    "plugins/xiuxian/game/core/retreat/",
    "plugins/xiuxian/game/core/medicine/",
    "plugins/xiuxian/game/core/cultivation_transfer/",
    "plugins/xiuxian/game/core/trade/",
    "plugins/xiuxian/game/core/location/",
    "plugins/xiuxian/game/core/visibility/",
    "plugins/xiuxian/game/features/wangye/",
    "plugins/xiuxian/game/features/chakan_wupin/",
    "plugins/xiuxian/game/features/chakan_juese/",
    "plugins/xiuxian/game/features/zhanbao/",
    "plugins/xiuxian/game/features/zhuangpei/",
    "plugins/xiuxian/game/features/tanxian/",
    "plugins/xiuxian/game/features/biguan/",
    "plugins/xiuxian/game/features/caiyao/",
    "plugins/xiuxian/game/features/caikuang/",
    "plugins/xiuxian/game/features/weizhi/",
    "plugins/xiuxian/game/features/daolv_jiejiao/",
    "plugins/xiuxian/game/features/daolv_peiyang/",
    "plugins/xiuxian/game/features/daolv_shiyong/",
    "plugins/xiuxian/game/features/xinglu/",
    "plugins/xiuxian/game/features/zongmen/",
    "plugins/xiuxian/game/features/zongmen_cangjing/",
    "plugins/xiuxian/game/features/zongmen_shengchan/",
    "plugins/xiuxian/game/features/zongmen_wanzhen/",
    "plugins/xiuxian/game/features/zongmen_tongxing/",
    "plugins/xiuxian/game/features/zongmen_zhan/",
    "plugins/xiuxian/game/features/ditu/",
    "plugins/xiuxian/game/features/qiecuo/",
    "plugins/xiuxian/game/features/duiwu/",
    "plugins/xiuxian/game/features/jiaoyi/",
    "plugins/xiuxian/game/features/zongmen_sheshi/",
)
ALWAYS = True

ROOT = Path(__file__).resolve().parents[3]
AUDITED = {
    "plugins.xiuxian.game.core.database": ROOT / "文档/架构/包审计/database.md",
    "plugins.xiuxian.game.core.data": ROOT / "文档/架构/包审计/data.md",
    "plugins.xiuxian.game.core.action_group": ROOT / "文档/架构/包审计/action_group.md",
    "plugins.xiuxian.game.core.alchemy": ROOT / "文档/架构/包审计/alchemy.md",
    "plugins.xiuxian.game.core.asset": ROOT / "文档/架构/包审计/asset.md",
    "plugins.xiuxian.game.core.auto_travel": ROOT / "文档/架构/包审计/auto_travel.md",
    "plugins.xiuxian.game.core.growth": ROOT / "文档/架构/包审计/growth.md",
    "plugins.xiuxian.game.core.companion": ROOT / "文档/架构/包审计/companion.md",
    "plugins.xiuxian.game.core.activity": ROOT / "文档/架构/包审计/activity.md",
    "plugins.xiuxian.game.core.astral": ROOT / "文档/架构/包审计/astral.md",
    "plugins.xiuxian.game.core.bloodline": ROOT / "文档/架构/包审计/bloodline.md",
    "plugins.xiuxian.game.core.gift": ROOT / "文档/架构/包审计/gift.md",
    "plugins.xiuxian.game.core.innate_treasure": ROOT / "文档/架构/包审计/innate_treasure.md",
    "plugins.xiuxian.game.core.duel": ROOT / "文档/架构/包审计/duel.md",
    "plugins.xiuxian.game.core.enemy": ROOT / "文档/架构/包审计/enemy.md",
    "plugins.xiuxian.game.core.item_catalog": ROOT / "文档/架构/包审计/item_catalog.md",
    "plugins.xiuxian.game.core.pool": ROOT / "文档/架构/包审计/pool.md",
    "plugins.xiuxian.game.core.player_state": ROOT / "文档/架构/包审计/player_state.md",
    "plugins.xiuxian.game.core.save_integrity": ROOT / "文档/架构/包审计/save_integrity.md",
    "plugins.xiuxian.game.core.transaction_log": ROOT / "文档/架构/包审计/transaction_log.md",
    "plugins.xiuxian.game.core.promotion": ROOT / "文档/架构/包审计/promotion.md",
    "plugins.xiuxian.game.core.world": ROOT / "文档/架构/包审计/world.md",
    "plugins.xiuxian.game.core.character": ROOT / "文档/架构/包审计/character.md",
    "plugins.xiuxian.game.core.exploration": ROOT / "文档/架构/包审计/exploration.md",
    "plugins.xiuxian.game.core.combat": ROOT / "文档/架构/包审计/combat.md",
    "plugins.xiuxian.game.core.forging": ROOT / "文档/架构/包审计/forging.md",
    "plugins.xiuxian.game.core.sect_facilities": ROOT / "文档/架构/包审计/sect_facilities.md",
    "plugins.xiuxian.game.core.formation": ROOT / "文档/架构/包审计/formation.md",
    "plugins.xiuxian.game.core.hosting": ROOT / "文档/架构/包审计/hosting.md",
    "plugins.xiuxian.game.core.injury": ROOT / "文档/架构/包审计/injury.md",
    "plugins.xiuxian.game.core.team": ROOT / "文档/架构/包审计/team.md",
    "plugins.xiuxian.game.core.sect": ROOT / "文档/架构/包审计/sect.md",
    "plugins.xiuxian.game.core.sect_assets": ROOT / "文档/架构/包审计/sect_assets.md",
    "plugins.xiuxian.game.core.sect_library": ROOT / "文档/架构/包审计/sect_library.md",
    "plugins.xiuxian.game.core.sect_production": ROOT / "文档/架构/包审计/sect_production.md",
    "plugins.xiuxian.game.core.sect_progress": ROOT / "文档/架构/包审计/sect_progress.md",
    "plugins.xiuxian.game.core.sect_war": ROOT / "文档/架构/包审计/sect_war.md",
    "plugins.xiuxian.game.core.gathering": ROOT / "文档/架构/包审计/gathering.md",
    "plugins.xiuxian.game.core.retreat": ROOT / "文档/架构/包审计/retreat.md",
    "plugins.xiuxian.game.core.medicine": ROOT / "文档/架构/包审计/medicine.md",
    "plugins.xiuxian.game.core.cultivation_transfer": ROOT / "文档/架构/包审计/cultivation_transfer.md",
    "plugins.xiuxian.game.core.trade": ROOT / "文档/架构/包审计/trade.md",
    "plugins.xiuxian.game.core.location": ROOT / "文档/架构/包审计/location.md",
    "plugins.xiuxian.game.core.visibility": ROOT / "文档/架构/包审计/visibility.md",
    "plugins.xiuxian.game.features.wangye": ROOT / "文档/架构/包审计/wangye.md",
    "plugins.xiuxian.game.features.chakan_wupin": ROOT / "文档/架构/包审计/chakan_wupin.md",
    "plugins.xiuxian.game.features.chakan_juese": ROOT / "文档/架构/包审计/chakan_juese.md",
    "plugins.xiuxian.game.features.zhanbao": ROOT / "文档/架构/包审计/zhanbao.md",
    "plugins.xiuxian.game.features.zhuangpei": ROOT / "文档/架构/包审计/zhuangpei.md",
    "plugins.xiuxian.game.features.tanxian": ROOT / "文档/架构/包审计/tanxian.md",
    "plugins.xiuxian.game.features.biguan": ROOT / "文档/架构/包审计/biguan.md",
    "plugins.xiuxian.game.features.caiyao": ROOT / "文档/架构/包审计/caiyao.md",
    "plugins.xiuxian.game.features.caikuang": ROOT / "文档/架构/包审计/caikuang.md",
    "plugins.xiuxian.game.features.weizhi": ROOT / "文档/架构/包审计/weizhi.md",
    "plugins.xiuxian.game.features.daolv_jiejiao": ROOT / "文档/架构/包审计/daolv_jiejiao.md",
    "plugins.xiuxian.game.features.daolv_peiyang": ROOT / "文档/架构/包审计/daolv_peiyang.md",
    "plugins.xiuxian.game.features.daolv_shiyong": ROOT / "文档/架构/包审计/daolv_shiyong.md",
    "plugins.xiuxian.game.features.xinglu": ROOT / "文档/架构/包审计/xinglu.md",
    "plugins.xiuxian.game.features.zongmen": ROOT / "文档/架构/包审计/zongmen.md",
    "plugins.xiuxian.game.features.zongmen_cangjing": ROOT / "文档/架构/包审计/zongmen_cangjing.md",
    "plugins.xiuxian.game.features.zongmen_shengchan": ROOT / "文档/架构/包审计/zongmen_shengchan.md",
    "plugins.xiuxian.game.features.zongmen_wanzhen": ROOT / "文档/架构/包审计/zongmen_wanzhen.md",
    "plugins.xiuxian.game.features.zongmen_tongxing": ROOT / "文档/架构/包审计/zongmen_tongxing.md",
    "plugins.xiuxian.game.features.zongmen_zhan": ROOT / "文档/架构/包审计/zongmen_zhan.md",
    "plugins.xiuxian.game.features.ditu": ROOT / "文档/架构/包审计/ditu.md",
    "plugins.xiuxian.game.features.qiecuo": ROOT / "文档/架构/包审计/qiecuo.md",
    "plugins.xiuxian.game.features.duiwu": ROOT / "文档/架构/包审计/duiwu.md",
    "plugins.xiuxian.game.features.jiaoyi": ROOT / "文档/架构/包审计/jiaoyi.md",
    "plugins.xiuxian.game.features.zongmen_sheshi": ROOT / "文档/架构/包审计/zongmen_sheshi.md",
}


def test_audited_packages_document_public_surface():
    missing: list[str] = []
    for package, path in AUDITED.items():
        if not path.is_file():
            missing.append(f"{package} (document)")
            continue
        text = path.read_text(encoding="utf-8")
        module = importlib.import_module(package)
        for name in getattr(module, "__all__", ()):
            if name not in text:
                missing.append(f"{package}.{name}")
    assert missing == [], "包审计缺少公开面说明：" + ", ".join(sorted(missing))

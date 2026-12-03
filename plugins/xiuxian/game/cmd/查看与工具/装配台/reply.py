"""装配槽位、回放记录和装配码的模板字段。"""


from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.zhuangpei import ZhuangpeiResult


def scheme_values(result: ZhuangpeiResult) -> dict[str, object]:
    return {
        "装配列表": [
            {
                "分类": markdown_literal(str(slot["分类"])),
                "槽位": slot["槽位"],
                "名称": markdown_literal(str(slot["名称"])),
                "品级": markdown_literal(str(slot["品级"])),
            }
            for slot in result.entries
        ],
        "历史明细": [{"说明": markdown_literal(line)} for line in result.legacy_lines],
        "全部为空": not result.entries and not result.legacy_lines,
        "已回放": result.replayed,
        "装配码": markdown_literal(result.code),
    }

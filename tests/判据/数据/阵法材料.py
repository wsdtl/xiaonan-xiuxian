"""判据 数据-126｜阵法材料身份

域：数据 / 炼制
规则来源：阵法由两条阵核材料唯一标识，不按地形匹配
判什么：54 座阵法无地形字段、两条阵核存在且全库唯一、说明不写地形开头。
不判什么：不判具体数值与战斗强度。
覆盖：data/物品/内容/阵法/、data/玩法/炼制/炼阵/规则/。
反例：阵法又写回地形，或阵核缺一条。
"""
import json
from pathlib import Path

COVERS = (
    "data/物品/内容/阵法/",
    "data/玩法/炼制/炼阵/规则/",
)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_formation_identity_is_materials_only(services) -> None:
    root = ROOT / "data/物品/内容/阵法"
    paths = sorted(root.glob("*.json"))
    assert len(paths) == 54
    minerals = services.core.data.entities("基础物品")
    cores: list[str] = []
    signatures: set[str] = set()
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert "地形" not in data, path
        assert not {"宏观监测", "阵法核心"} & set(data), path
        assert len(data["阵核"]) == 2, path
        growth = data.get("轮转成长") or {}
        assert float(growth.get("每层增幅", 0)) > 0, path
        assert int(growth.get("最高层", 0)) > 0, path
        signatures.add(
            json.dumps(
                [data.get("基础"), data.get("检测"), growth],
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        for core in data["阵核"]:
            assert core in minerals, (path, core)
            cores.append(core)
        description = data["说明"]
        assert "为核" in description, path
        assert "\n\n" not in description, path
        assert "道德经" not in description, path
        assert "检测" not in description, path
    assert len(cores) == 108
    assert len(set(cores)) == 108
    assert len(signatures) == 54

    contract = json.loads(
        (
            ROOT
            / "data/玩法/炼制/炼阵/规则/阵法字段契约.json"
        ).read_text(encoding="utf-8")
    )
    optional = contract[0]["可选字段"]
    assert "地形" not in optional

"""判据 架构-页面文档

域：架构
规则来源：文档/架构/页面/README.md、代码边界地图.md。
判什么：每个 PageContribution 都有一页纸，且写清 key、路由与页面资源。
不判什么：文案正确性、页面视觉、领域规则。
覆盖：COVERS 声明页面清单与页面文档目录。
"""

from __future__ import annotations

from pathlib import Path

from plugins.xiuxian import web_pages

COVERS = (
    "plugins/xiuxian/game/web/contributions.py",
    "文档/架构/页面/",
)
ALWAYS = True

ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "文档" / "架构" / "页面"


def test_every_page_has_a_code_map():
    missing: list[str] = []
    for contribution in web_pages():
        spec = contribution.spec
        path = DOCS / f"{spec.key}.md"
        if not path.is_file():
            missing.append(spec.key)
            continue
        text = path.read_text(encoding="utf-8")
        if spec.path not in text:
            missing.append(f"{spec.key} (path)")
        if not contribution.module or contribution.module not in text:
            missing.append(f"{spec.key} (module)")
    assert missing == [], "页面缺少一页纸或资源说明：" + ", ".join(sorted(missing))

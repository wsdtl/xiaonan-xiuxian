"""判据 架构｜页面模块契约：模块从平台给的挂载点取 DOM，不跨页抓全局 id。"""

from __future__ import annotations

import re
from pathlib import Path

COVERS = ("plugins/xiuxian/static/",)

ROOT = Path(__file__).resolve().parents[3]


def _page_modules() -> list[Path]:
    modules = sorted((ROOT / "plugins" / "xiuxian" / "static").rglob("app.js"))
    modules.append(ROOT / "plugins" / "xiuxian" / "static" / "battle-report" / "index-form.js")
    return modules


def test_page_modules_mount_into_the_given_root() -> None:
    for path in _page_modules():
        text = path.read_text(encoding="utf-8")
        relative = path.relative_to(ROOT).as_posix()
        assert re.search(r"export function mount\((root|host)\b", text), relative
        assert "document.getElementById(" not in text, relative
        assert "window.location.pathname" not in text, relative

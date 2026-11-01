from __future__ import annotations

import argparse
import difflib
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "tools" / "回复样本" / "样本"
CURRENT = ROOT / "_输出" / "回复样本"


def normalize(text: str) -> str:
    text = re.sub(r"20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", "<时间>", text)
    text = re.sub(r"20\d{2}-\d{2}-\d{2} \d{2}:\d{2}", "<时间>", text)
    text = re.sub(r"http://[^\s)]+/battle/[^\s)]+", "<战报链接>", text)
    # 站点域名随部署而变，只归一主机，保留路径；战报链接已在上一步整体归一。
    text = re.sub(r"https?://[^/\s)]+", "<站点>", text)
    text = re.sub(r"\b[0-9a-f]{24,}\b", "<编号>", text)
    return text


def components() -> list[Path]:
    return sorted(SAMPLES.glob("*.md"))


def compare(component: Path) -> bool:
    current = CURRENT / component.name
    if not current.exists():
        print(f"MISSING current: {current}")
        return False
    expected = normalize(component.read_text(encoding="utf-8"))
    actual = normalize(current.read_text(encoding="utf-8"))
    if expected == actual:
        print(f"OK {component.name}")
        return True
    print(f"DIFF {component.name}")
    diff = difflib.unified_diff(
        expected.splitlines(),
        actual.splitlines(),
        fromfile="sample",
        tofile="current",
        lineterm="",
    )
    for line in list(diff)[:200]:
        print(line)
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--update", action="store_true", help="用当前输出覆盖样本")
    parser.add_argument("--component", help="只处理某个文件，如 01-查看.md")
    args = parser.parse_args()

    targets = components()
    if args.component:
        targets = [p for p in targets if p.name == args.component]
        if not targets:
            print(f"unknown component: {args.component}")
            return 2

    if args.update:
        for component in targets:
            current = CURRENT / component.name
            if not current.exists():
                print(f"skip missing current: {current}")
                continue
            shutil.copyfile(current, component)
            print(f"UPDATED {component.name}")
        return 0

    return 0 if all(compare(component) for component in targets) else 1


if __name__ == "__main__":
    sys.exit(main())

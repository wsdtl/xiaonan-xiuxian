from pathlib import Path

BASE = Path(__file__).resolve().parent
samples = sorted((BASE / "样本").glob("*.md"))
lines = ["# 回复样本编号索引", "", "编号固定，不再重排。交流时直接报编号。", "", "| 编号 | 文件 |", "|---|---|"]
for path in samples:
    number, name = path.stem.split("-", 1)
    lines.append(f"| {number} | {path.name} |")
lines += ["", f"共 {len(samples)} 份样本。"]
(BASE / "样本索引.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("WROTE", len(samples))

from pathlib import Path
base = Path("_输出/回复样本")
total = 0
for path in sorted(base.glob("[0-9][0-9]-*.md")):
    count = sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("## "))
    total += count
    print(path.name, count)
print("TOTAL", total)

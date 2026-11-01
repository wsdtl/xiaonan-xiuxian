from pathlib import Path
base = Path("_输出/回复样本")
snippet = (base / "duel-team-busy-snippet.md").read_text(encoding="utf-8")
target = base / "03-切磋.md"
text = target.read_text(encoding="utf-8")
if "## 16. 目标已有待处理" not in text:
    target.write_text(text.rstrip() + "\n\n" + snippet.rstrip() + "\n", encoding="utf-8")
print("ok")

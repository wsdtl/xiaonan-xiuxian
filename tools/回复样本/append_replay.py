from pathlib import Path
base = Path("_输出/回复样本")
snippet = (base / "replay-snippet.md").read_text(encoding="utf-8")
target = base / "02-探险.md"
text = target.read_text(encoding="utf-8")
if "## 17. 旧结算重放" not in text:
    target.write_text(text.rstrip() + "\n\n" + snippet.rstrip() + "\n", encoding="utf-8")
print("ok")

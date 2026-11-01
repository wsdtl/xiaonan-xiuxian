from pathlib import Path
base = Path("_输出/回复样本")
snippet = (base / "reports-cap-snippet.md").read_text(encoding="utf-8")
target = base / "05-战报.md"
text = target.read_text(encoding="utf-8")
if "## 5. 组队五条上限" not in text:
    target.write_text(text.rstrip() + "\n\n" + snippet.rstrip() + "\n", encoding="utf-8")
print("ok")

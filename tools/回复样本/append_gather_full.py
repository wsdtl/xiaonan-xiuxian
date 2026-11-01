from pathlib import Path
base = Path("_输出/回复样本")
snippet = (base / "gather-full-snippet.md").read_text(encoding="utf-8")
target = base / "07-采药.md"
text = target.read_text(encoding="utf-8")
if "## 11. 道侣满轮进度" not in text:
    target.write_text(text.rstrip() + "\n\n" + snippet.rstrip() + "\n", encoding="utf-8")
print("ok")

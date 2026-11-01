from pathlib import Path
base = Path("_输出/回复样本")
snippet = (base / "retreat-full-snippet.md").read_text(encoding="utf-8")
target = base / "06-闭关.md"
text = target.read_text(encoding="utf-8")
if "## 11. 队伍满轮进度" not in text:
    text = text.rstrip() + "\n\n" + snippet.rstrip() + "\n"
    target.write_text(text, encoding="utf-8")
print("ok")

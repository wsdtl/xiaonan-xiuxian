from pathlib import Path
base = Path("_输出/回复样本")
snippet = (base / "team-full-snippet.md").read_text(encoding="utf-8")
snippet = snippet.replace("玩家：P:队满甲", "玩家：P:队满戊")
target = base / "02-探险.md"
text = target.read_text(encoding="utf-8")
if "## 15. 队伍满局进度" not in text:
    text = text.rstrip() + "\n\n" + snippet.rstrip() + "\n"
    target.write_text(text, encoding="utf-8")
print("ok")

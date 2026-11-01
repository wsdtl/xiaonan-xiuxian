from pathlib import Path
base = Path("_输出/回复样本")
snippet = (base / "sect-expired-snippet.md").read_text(encoding="utf-8")
target = base / "04-宗门战.md"
text = target.read_text(encoding="utf-8")
if "## 24. 战书过期" not in text:
    target.write_text(text.rstrip() + "\n\n" + snippet.rstrip() + "\n", encoding="utf-8")
print("ok")

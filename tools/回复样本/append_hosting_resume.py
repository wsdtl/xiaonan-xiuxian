from pathlib import Path
base = Path("_输出/回复样本")
snippet = (base / "hosting-resume2-snippet.md").read_text(encoding="utf-8")
target = base / "13-托管.md"
text = target.read_text(encoding="utf-8")
if "## 16. 继续托管成功" not in text:
    target.write_text(text.rstrip() + "\n\n" + snippet.rstrip() + "\n", encoding="utf-8")
print("ok")

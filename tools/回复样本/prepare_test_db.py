import pathlib, sqlite3
ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "database" / "game.db"
OUT = ROOT / "_输出" / "回复样本" / "测试库"
OUT.mkdir(parents=True, exist_ok=True)
DST = OUT / "game.db"
if DST.exists():
    DST.unlink()
src = sqlite3.connect("file:" + str(SRC) + "?mode=ro", uri=True)
dst = sqlite3.connect(DST)
src.backup(dst)
dst.close(); src.close()
print("COPIED", DST, DST.stat().st_size)

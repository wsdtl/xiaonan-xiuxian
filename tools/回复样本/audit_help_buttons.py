import json, pathlib
rows=[]
for p in pathlib.Path("data").rglob("*.json"):
    try: d=json.loads(p.read_text(encoding="utf-8"))
    except Exception: continue
    stack=[d]
    while stack:
        x=stack.pop()
        if isinstance(x,list): stack.extend(x)
        elif isinstance(x,dict):
            if x.get("名称")=="查看帮助":
                rows.append((str(p),x.get("命令")))
            stack.extend(x.values())
for p,c in rows:
    if not c or not c.startswith("帮助 "):
        print(p,c)
print("total",len(rows))

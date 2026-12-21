from pathlib import Path
import json, shutil, sys
base=Path.cwd()/"src/main/resources"
cat=base/"lessons/catalog.json"
js=base/"static/js/academy.js"
if not cat.is_file() or not js.is_file(): sys.exit("Run from the rollingstone-mcp-academy directory")
payload=Path(__file__).resolve().parent
lesson=json.loads((payload/"lesson.json").read_text())
data=json.loads(cat.read_text())
group=next(g for g in data["groups"] if g["id"]=="mcp")
for target in (cat,js):
    backup=target.with_name(target.name+".before-mental-model.bak")
    if not backup.exists(): shutil.copy2(target,backup)
for items,entry in [(data["lessons"],lesson),(group["lessons"],{k:lesson[k] for k in ("id","title")})]:
    items[:]=[x for x in items if x["id"]!=lesson["id"]]
    idx=next((i+1 for i,x in enumerate(items) if x["id"]=="mcp/fundamentals"),len(items))
    items.insert(idx,entry)
cat.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
text=js.read_text()
if "/* MCP Academy integration complexity calculator */" not in text:
    js.write_text(text+"\n"+(payload/"calculator.js").read_text())
print("PASS: MCP > MCP explained through LangGraph")
print("Restart Academy and visit http://localhost:8131/learn/mcp/langgraph-mental-model")

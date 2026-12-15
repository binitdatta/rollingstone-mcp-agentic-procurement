from pathlib import Path
import re
import xml.etree.ElementTree as ET
p=Path(__file__).resolve().parent.parent / "pom.xml"
s=p.read_text(encoding="utf-8")
root=ET.fromstring(s)
ns={"m":"http://maven.apache.org/POM/4.0.0"}
modules=root.find("m:modules",ns)
if modules is None:
    raise SystemExit("Parent modules section not found")
if any((m.text or "").strip()=="rollingstone-ai-employee-service" for m in modules):
    print("AI employee module already registered")
else:
    if s.count("</modules>") != 1:
        raise SystemExit("Unexpected parent POM format; no changes made")
    updated=s.replace("</modules>","<module>rollingstone-ai-employee-service</module></modules>",1)
    ET.fromstring(updated)
    backup=p.with_name("pom.xml.before-ai-employee")
    if not backup.exists(): backup.write_text(s,encoding="utf-8")
    p.write_text(updated,encoding="utf-8")
    print("AI employee module registered; original POM backed up")

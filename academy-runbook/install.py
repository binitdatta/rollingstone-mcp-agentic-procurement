#!/usr/bin/env python3
from pathlib import Path
import argparse, datetime, shutil, re

def install(root):
    root=root.resolve()
    r=root/'src/main/resources/templates'
    controller=root/'src/main/java/com/rollingstone/academy/AcademyController.java'
    layout=r/'layout.html'
    target=r/'runbook.html'
    content=(Path(__file__).resolve().parent/'runbook.html').read_bytes()
    if root.name!='rollingstone-agentic-ai-academy':
        raise SystemExit('Refusing to modify anything except rollingstone-agentic-ai-academy.')
    for f in (controller,layout,root/'pom.xml'):
        if not f.is_file(): raise SystemExit(f'Missing expected Academy file: {f}')
    c=controller.read_text(); l=layout.read_text()
    for frag in ('head','nav','footer','scripts'):
        if f'th:fragment="{frag}"' not in l: raise SystemExit('Missing shared fragment: '+frag)
    method=''' @GetMapping("/runbook")
 public String runbook(Model model) {
  model.addAttribute("title", "Deployment Runbook");
  model.addAttribute("currentPath", "runbook");
  return "runbook";
 }
'''
    if method not in c:
        if '"/runbook"' in c: raise SystemExit('Existing runbook route differs; no changes applied.')
        if '@ModelAttribute("groups")' not in c or not c.rstrip().endswith('}'):
            raise SystemExit('Controller differs from expected contract; no changes applied.')
        pos=c.rfind('}'); c=c[:pos]+method+c[pos:]
    marker='<li id="deployment-runbook-nav" class="nav-item"><a class="nav-link" th:href="@{/runbook}" th:classappend="${currentPath == \'runbook\'} ? \'active\' : \'\'"><i class="bi bi-terminal me-1"></i>Runbook</a></li>'
    if marker not in l:
        if 'deployment-runbook-nav' in l: raise SystemExit('Existing navigation link differs; no changes applied.')
        anchor='</ul><button id="presenterToggle"'
        if l.count(anchor)!=1: raise SystemExit('Navigation insertion point differs; no changes applied.')
        l=l.replace(anchor,marker+anchor,1)
    if target.exists() and target.read_bytes()!=content: raise SystemExit('Existing runbook differs; preserve it before installation.')
    updates={controller:c.encode(),layout:l.encode(),target:content}
    updates={f:b for f,b in updates.items() if not f.exists() or f.read_bytes()!=b}
    if not updates:
        print('PASS: Already installed; no files changed.'); return
    backup=root/'.academy-backups'/('runbook-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    for f in updates:
        if f.exists():
            dest=backup/f.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(f,dest)
    for f,b in updates.items(): f.write_bytes(b)
    print('PASS: Runbook installed at /runbook. Catalog unchanged. Backup:',backup)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--academy',type=Path,required=True);install(p.parse_args().academy)

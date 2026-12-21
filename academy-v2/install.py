#!/usr/bin/env python3
"""Merge the Academy 2.0 curriculum into an existing Academy. No service actions."""
from pathlib import Path
import argparse, json, shutil, tempfile, os, datetime
HERE=Path(__file__).resolve().parent
PAYLOAD=json.loads((HERE/'curriculum.json').read_text())
def check(c):
 ids=[l['id'] for l in c['lessons']]; assert len(ids)==len(set(ids)), 'duplicate lesson ID'
 links=[l['id'] for g in c['groups'] for l in g['lessons']]; assert sorted(links)==sorted(ids),'navigation/catalog mismatch'
 assert len({g['id'] for g in c['groups']})==len(c['groups']),'duplicate group'
 for l in c['lessons']:
  assert len(l['id'].split('/'))==2,l['id']; assert all(k in c['sources'] for k in l['sources']),l['id']
  sections=[s['id'] for s in l['sections']]; assert len(sections)==len(set(sections)),l['id']
 return len(ids),len(c['groups']),len(c['sources'])
def merge(c):
 byid={l['id']:l for l in c['lessons']}; groups={g['id']:g for g in c['groups']};notes=[]
 for gid,(title,icon) in PAYLOAD['groups'].items():
  if gid not in groups:
   g={'id':gid,'title':title,'icon':icon,'lessons':[]};c['groups'].append(g);groups[gid]=g
 for sid,source in PAYLOAD['sources'].items():
  if sid in c['sources'] and c['sources'][sid]!=source:raise ValueError('Source ID conflict: '+sid)
  c['sources'][sid]=source
 for lid,u in PAYLOAD['updates'].items():
  if lid not in byid:notes.append('Original lesson absent: '+lid);continue
  current=byid[lid]; old=u['original']
  for k,v in u['changes'].items():
   if k=='sections':
    original={s['id']:s for s in old[k]}; desired={s['id']:s for s in v}
    for i,s in enumerate(current[k]):
     if s['id'] in desired and original[s['id']]!=desired[s['id']]:
      if s==original[s['id']]:current[k][i]=desired[s['id']]
      elif s!=desired[s['id']]:
       new_id='v2-update-'+s['id']
       if not any(x['id']==new_id for x in current[k]):
        current[k][i]={'id':s['id'],'title':s['title']+' (local / historical content)','body':'<p><strong>Retained local text; see the Academy 2.0 update below for current scope.</strong></p>'+s['body']}
        current[k].append({**desired[s['id']],'id':new_id,'title':'Academy 2.0: '+desired[s['id']]['title']});notes.append('Preserved customized section: '+lid+'/'+s['id'])
   elif k=='sources':current[k]=list(dict.fromkeys(current[k]+v))
   elif current.get(k)==old.get(k) or current.get(k)==v:current[k]=v
   else:notes.append('Preserved customized field: '+lid+'/'+k)
 for l in PAYLOAD['lessons']:
  if l['id'] not in byid:
   c['lessons'].append(l);byid[l['id']]=l
   gid=l['id'].split('/')[0];groups[gid]['lessons'].append({'id':l['id'],'title':l['title']})
  elif byid[l['id']]!=l:notes.append('Preserved existing lesson: '+l['id'])
 # Preserve order and local additions; synchronize nav titles with the actual lesson.
 for g in c['groups']:
  for link in g['lessons']:link['title']=byid[link['id']]['title']
 check(c);return c,notes

def atomic(path,data):
 path.parent.mkdir(parents=True,exist_ok=True)
 fd,tmp=tempfile.mkstemp(prefix='academy2-',dir=path.parent)
 try:
  with os.fdopen(fd,'wb') as f:f.write(data)
  os.replace(tmp,path)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
def install(root):
 root=root.resolve();r=root/'src/main/resources';cat=r/'lessons/catalog.json';layout=r/'templates/layout.html';home=r/'templates/home.html';js=r/'static/js/academy.js'
 for p in (cat,layout,home,js,root/'pom.xml'):
  if not p.is_file():raise FileNotFoundError(f'Not the existing Academy root: {p}')
 c,notes=merge(json.loads(cat.read_text()));counts=check(c)
 updates={cat:(json.dumps(c,ensure_ascii=False,indent=2)+'\n').encode()}
 text=layout.read_text()
 for a,b in [('Validated read-only POC · Multi-domain Alex deferred','Live read-only POC · Isolated transactional acceptance · Deployment boundaries apply'),('RollingStone MCP Academy\'','RollingStone MCP Academy 2.0\''),('>MCP Academy</span>','>MCP Academy 2.0</span>')]:text=text.replace(a,b)
 if '/css/workforce.css' not in text:
  if '</head>' not in text:raise ValueError('Missing head in layout')
  text=text.replace('</head>','<link rel="stylesheet" th:href="@{/css/workforce.css}"></head>',1)
 if '/js/workforce-labs.js' not in text:
  marker='<script th:src="@{/js/academy.js}"></script>'
  if marker not in text:raise ValueError('Existing script tag not found; preserve custom template and inspect manually')
  text=text.replace(marker,marker+'<script th:src="@{/js/workforce-labs.js}"></script>')
 updates[layout]=text.encode()
 text=home.read_text()
 replacements={'Model Context Protocol in Enterprise Procurement':'Enterprise Agentic AI &amp; Autonomous Workforce','Explore the architecture, business domains, Java and Python foundations, OAuth2 delegation, MCP tools and AI governance of a working read-only platform.':'Study the complete RollingStone architecture: secure MCP, scheduled AI employees, deterministic replenishment, transactional procurement, human approvals and runtime governance.','4 REST services':'5 REST services','39 validated tools':'39 read + 3 lab write tools','5 database schemas':'15 curriculum groups','Alex currently supports Supplier only. Multi-domain orchestration and transactional tools are deferred.':'Live assessment is read-only. Transactional purchasing is validated in isolated test environments. Full operational deployment and 24-hour validation are not established.'}
 for a,b in replacements.items():text=text.replace(a,b)
 if 'id="academy2-path"' not in text:
  marker='<section class="mt-4">'
  panel='<section id="academy2-path" class="card p-3 mt-4"><h2 class="h4">Academy 2.0 · Start here</h2><p>Follow the full architecture, then practice the five interactive teaching labs. All examples run locally in the browser and cannot mutate business data.</p><div class="d-flex flex-wrap gap-2"><a class="btn btn-primary" th:href="@{/learn/architecture/workforce}">Architecture</a><a class="btn btn-outline-primary" th:href="@{/learn/replenishment/scenarios}">Replenishment lab</a><a class="btn btn-outline-primary" th:href="@{/learn/authority/thresholds}">Authority lab</a><a class="btn btn-outline-primary" th:href="@{/learn/approval/quorum}">Approval lab</a><a class="btn btn-outline-primary" th:href="@{/learn/governance/cost-reservation}">Cost lab</a><a class="btn btn-outline-primary" th:href="@{/learn/demos/simple-demo}">Business demo</a></div></section>'
  if marker not in text:raise ValueError('Existing home layout changed; cannot safely insert start panel')
  text=text.replace(marker,panel+marker,1)
 updates[home]=text.encode()
 text=js.read_text()
 if '/* MCP Academy integration complexity calculator */' not in text:text+='\n'+(HERE/'langgraph-calculator.js').read_text()
 updates[js]=text.encode()
 for target,asset in [(r/'static/js/workforce-labs.js','workforce-labs.js'),(r/'static/css/workforce.css','workforce.css'),(root/'README-ACADEMY-2.md','README.md')]:updates[target]=(HERE/asset).read_bytes()
 # Back up every modified existing file, including custom templates, before writing.
 changed={p:b for p,b in updates.items() if not p.exists() or p.read_bytes()!=b}
 if changed:
  backup=root/'.academy-backups'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
  for p in changed:
   if p.exists():dest=backup/p.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
  for p,b in changed.items():atomic(p,b)
  print('Backup:',backup)
 else:print('Already installed; no files changed.')
 print(f'PASS: Academy catalog integrity — {counts[0]} lessons, {counts[1]} groups, {counts[2]} source snapshots')
 for n in notes:print('NOTE:',n)
 return counts
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--academy',type=Path,required=True);args=p.parse_args();install(args.academy)

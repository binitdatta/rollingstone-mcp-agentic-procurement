"""Offline installer tests; the existing Maven route test validates rendered pages locally."""
import copy, json, unittest
from pathlib import Path
import install
P=install.PAYLOAD
class MergeTests(unittest.TestCase):
 def setUp(self):
  # Baseline shape reconstructed from delivered original and all referenced sources.
  self.c={'groups':[],'lessons':[],'sources':{}}
  for lid,u in P['updates'].items():
   l=copy.deepcopy(u['original']);self.c['lessons'].append(l)
   for s in l['sources']:self.c['sources'][s]={'name':s,'path':'baseline','origin':'baseline','text':''}
  gids={l['id'].split('/')[0] for l in self.c['lessons']+P['lessons']}-set(P['groups'])
  for g in sorted(gids):self.c['groups'].append({'id':g,'title':g,'icon':'bi-book','lessons':[{'id':l['id'],'title':l['title']} for l in self.c['lessons'] if l['id'].startswith(g+'/')]})
 def test_merge_and_repeat(self):
  c,_=install.merge(self.c);first=copy.deepcopy(c);install.merge(c);self.assertEqual(c,first)
 def test_custom_content(self):
  l=self.c['lessons'][0];l['sections'][0]['body']='<p>Local customized material.</p>';l['title']='Local custom title';c,_=install.merge(self.c);self.assertEqual(l['title'],'Local custom title');self.assertIn('Local customized material',l['sections'][0]['body']);self.assertTrue(any(x['id'].startswith('v2-update-') for x in l['sections']))
 def test_langgraph_already_installed(self):
  lang=copy.deepcopy(P['lessons'][0]);self.c['lessons'].append(lang);next(g for g in self.c['groups'] if g['id']=='mcp')['lessons'].append({'id':lang['id'],'title':lang['title']});c,_=install.merge(self.c);self.assertEqual(sum(l['id']==lang['id'] for l in c['lessons']),1)
 def test_source_collision(self):
  k=next(iter(P['sources']));self.c['sources'][k]={'text':'different'}
  with self.assertRaises(ValueError):install.merge(self.c)
 def test_unique_ids(self):
  c,_=install.merge(self.c);self.assertEqual(len({l['id'] for l in c['lessons']}),len(c['lessons']))
 def test_no_source_dangling(self):
  c,_=install.merge(self.c);install.check(c)
if __name__=='__main__':unittest.main(verbosity=2)

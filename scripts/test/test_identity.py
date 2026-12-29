from unittest import TestCase
import test_team
import team,lifetime

class Profiles(TestCase):
 def test_own(self):
  row={}
  a=dict(summary='启动')
  team.update_profile(row,a,[dict(sender='astra',decision='1',text='【天河】日更\n验收')])
  self.assertEqual(a['summary'],'【天河】日更\n启动')
  team.update_profile(row,dict(summary='【子夜】测试复跑\n细节'),[])
  team.update_profile(row,{},[dict(sender='peer',text='【越权】修改')])
  self.assertEqual(row['display_profile'],'【子夜】测试复跑')
 def test_remove(self):
  c=[dict(to='a',action='end',seconds=0)]
  for status in ('failed','pending','running','uncertain','done'):
   r={'a':dict(status=status,calls=1)}
   if status in ('running','uncertain'):
    with self.assertRaises(ValueError):lifetime.validate(c,[],r,[],{'a':10},removable=['a'])
    continue
   lifetime.validate(c,[],r,[],{'a':10},removable=['a'])
   log=[dict(action='wait',controls=c)]
   self.assertTrue(team.settled({'team':{'reserve':['a']}},'a',r['a'],lifetime.policies(log)))
   with self.assertRaises(ValueError):lifetime.validate([], [dict(to='a')],r,log,{'a':10})
   if status!='done':
    with self.assertRaises(ValueError):lifetime.validate(c,[],r,[],{'a':10})

import unittest,copy,tempfile,sys,types
from pathlib import Path
from unittest.mock import patch
from analysis_tools import context_summary
def row(n,v,t,b='x'):
    return dict(batch=b,mode='ctx',input=n,speed=v,ttft=t,output=256,model='model',profile='p',label='test',seconds=10)
class Tests(unittest.TestCase):
    def test_order(self):
        a=[row(8192,30,5050),row(1024,40,1000),row(2048,10,100)]
        old=copy.deepcopy(a)
        self.assertEqual(context_summary(a),{'x':dict(small=1024,large=8192,slowdown_pct=25,extra_wait_s=4.05)})
        self.assertEqual(a,old)
    def test_groups(self):
        a=[row(5,9,0,'a'),row(6,10,100,'a'),row(2,4,50,'b'),row(7,2,90,'b')]
        self.assertEqual(context_summary(a)['a']['slowdown_pct'],-11.11)
        self.assertEqual(context_summary(a)['b']['slowdown_pct'],50)
    def test_bad(self):
        self.assertEqual(context_summary([{},row(1,0,3),row(3,4,2),row(6,8,-1),dict(row(8,1,3),mode='run')]),{})
    def test_report(self):
        with patch.dict(sys.modules,{'core':types.ModuleType('core'),'lab':types.ModuleType('lab')}):
            sys.modules['core'].PROFILES={}
            import experiments
            with patch.object(experiments,'store',return_value=[row(512,40,100),row(8192,30,2100)]), tempfile.TemporaryDirectory() as d:
                content=experiments.export(Path(d)).read_text(encoding='utf8')
                self.assertIn('Изменение скорости',content)
                self.assertTrue(list(Path(d).glob('*.csv')))

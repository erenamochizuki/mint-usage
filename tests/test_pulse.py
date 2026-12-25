"""Run with python -I -B -m unittest discover -s tests. No live model calls."""
from pathlib import Path
from unittest.mock import patch
import unittest
import sys
import tempfile
import os
import json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugins'/'mint-usage'))
import fingerprint as fp
import server

TARGET='gpt-6.3-astra'
SID='aaaaaaaa-1111-2222-3333-444444444444'
def rank(a,b):
    return {'decision':'scored','used':3,'calibrated':True,'rows':[
        {'model':TARGET,'prob':a},{'model':'gpt-6.2-astra','prob':b}]}

class Pulse(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(fp.assess(rank(.75,.25),TARGET)['verdict'],'match')
        self.assertEqual(fp.assess(rank(.7499,.2501),TARGET)['verdict'],'uncertain')
        self.assertEqual(fp.assess(rank(.98,.02),'gpt-6.2-astra')['verdict'],'mismatch')
        self.assertEqual(fp.assess(rank(.99,.01),'not-in-bank')['verdict'],'uncertain')
        for d in (dict(used=1),dict(calibrated=False),dict(decision='not_model'),dict(rows=[])):
            self.assertEqual(fp.assess({**rank(.999,.001),**d},TARGET)['verdict'],'uncertain')
    def test_parse_only_responses(self):
        msg=json.dumps({'type':'item.completed','item':{'type':'agent_message','text':','.join(map(str,range(1,176)))}}).encode()
        done=b'\n{"type":"turn.completed"}'
        self.assertEqual(len(fp.parse_output(msg+done,b'',0).split(',')),175)
        for extra in (b'\n{"type":"turn.failed"}',b'\n{"type":"item.started","item":{"type":"command_execution"}}',
                      b'\n{"type":"item.completed","item":{"type":"error","message":"fallback metadata"}}'):
            with self.assertRaises(fp.ProbeError):fp.parse_output(msg+extra+done,b'',0)
        with self.assertRaises(fp.ProbeError):fp.parse_output(msg,b'',0)
    def test_readonly_no_probes(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,CODEX_HOME=root),patch.object(fp,'sample') as sample,patch.object(fp,'config') as config,patch.object(server,'snapshot',return_value={'status':'ok'}):
            r=server.handle('tools/call',dict(name='mint_panel',arguments={},_meta={'threadId':SID}))
            self.assertIsNone(r['_meta']['usage']['route']['job'])
            r=server.handle('tools/call',dict(name='mint_refresh',arguments={},_meta={'threadId':SID}))
            self.assertEqual(r['_meta']['usage']['route']['status'],'unknown')
            sample.assert_not_called()
            config.assert_not_called()
    def test_explicit_consent_and_isolation(self):
        with patch.object(fp,'inspect_route',return_value={'model':TARGET,'effort':'ultra'}),patch.object(fp,'setup') as setup:
            for c,m,e in (('no',TARGET,'ultra'),(fp.COST,'other','ultra'),(fp.COST,TARGET,'low')):
                with self.assertRaises(fp.ProbeError):fp.start(SID,None,None,dict(confirm=c,model=m,effort=e))
            setup.assert_not_called()
        with self.assertRaises(ValueError):
            server.handle('tools/call',dict(name='mint_probe',arguments={'confirm':fp.COST,'command':'other'}))
        for t in server.TOOLS:
            self.assertEqual(t['_meta']['ui']['visibility'],['app'])
    def test_manual_data(self):
        for value in ('123',None,'123 hello '*100,'-1, '*200,'0, '*200,'356 '*300):
            with self.assertRaises(fp.ProbeError):fp.numbers(value)
        with patch.object(fp,'sample') as sample:
            job={'stop':fp.threading.Event(),'view':{'state':'checking','model':TARGET}}
            fp.worker(SID,None,None,job,[{'text':'1,2,3'}]*3)
            self.assertEqual(job['view']['state'],'error')
            sample.assert_not_called()

if __name__=='__main__':unittest.main()

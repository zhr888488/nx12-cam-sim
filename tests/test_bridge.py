"""Synthetic tests only. Do not start NX or require a real part."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from unittest import TestCase,skipUnless
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bridge'))
from configure import configure,install_project
from service import Service,read,safe_leaf


class BridgeTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.temp=Path(tmp.name);self.nx=self.temp/'模拟 NX';(self.nx/'NXBIN').mkdir(parents=True)
        (self.nx/'NXBIN'/'run_journal.exe').touch()
        self.root=configure(self.temp/'本地 测试目录',self.nx)
        env=patch.dict(os.environ);env.start();self.addCleanup(env.stop)
        self.svc=Service(self.root/'local.json')
        self.src=self.svc.inbox/'零件 2.prt';self.src.write_bytes(b'synthetic')
        for m in ('wake','worker_active'):
            mock=patch.object(self.svc,m,return_value=False);mock.start();self.addCleanup(mock.stop)

    def test_local_entries(self):
        wb=read(self.root/'WorkBuddy.json')['mcpServers']['nx12cam']
        ag=read(self.root/'Antigravity.json')['mcpServers']['nx12cam']
        dsh=read(self.root/'DeepSeek.patch.yml')[0]['config']
        for item in (wb,ag,dsh):
            self.assertEqual(item['args'],wb['args']);self.assertTrue(Path(item['command']).is_absolute())
            self.assertEqual(item['args'][-1],'stdio')
        self.assertEqual(dsh['transport'],'stdio')
        self.assertTrue(read(self.root/'Doubao/插件/mcp.json')['mcpServers']['nx12cam']['url'].endswith('.invalid/mcp'))

    def test_refuse_existing_client_changes(self):
        project=self.temp/'project';install_project(self.root,project)
        f=project/'.workbuddy/mcp.json';f.write_bytes(b'not our config')
        with self.assertRaises(FileExistsError):install_project(self.root,project)
        self.assertEqual(f.read_bytes(),b'not our config')

    def test_no_external_paths_or_protected_names(self):
        for s in ('测试.prt','已编程ABC.PRT','..\\bad.prt','file.txt','C:/file.prt','x:1.prt','.hidden.prt','a\n.prt'):
            with self.assertRaises(ValueError):safe_leaf(s)
        self.assertEqual(safe_leaf(self.src.name),self.src.name)
        with self.assertRaises(ValueError):self.svc.call('nx_program',{'filename':self.src.name,'output':'override'})
        with self.assertRaises(ValueError):self.svc.call('nx_export',{'job_id':'not-an-id'})

    def test_no_linked_inputs(self):
        os.link(self.src,self.src.with_name('别名.prt'))
        with self.assertRaises(ValueError):self.svc.input(self.src.name)

    def test_dedup_concurrent_requests(self):
        with ThreadPoolExecutor(6) as ex:
            jobs=list(ex.map(lambda _:self.svc.submit('nx_plan',self.src.name),range(10)))
        self.assertEqual(len(set(j['job_id'] for j in jobs)),1)
        a=self.svc.submit('nx_program',self.src.name);self.assertEqual(a['ahead'],1)
        with self.assertRaises(ValueError):self.svc.submit('nx_export',a['job_id'])

    @skipUnless(os.name=='nt','Windows lock')
    def test_worker_preserves_fifo_and_failed_state(self):
        keys=[self.svc.submit(t,self.src.name)['job_id'] for t in ('nx_plan','nx_program')]
        seen=[]
        def execute(row,job):
            seen.append(row['id'])
            if row['tool']=='nx_program':raise ValueError('Input changed')
            return {'ok':True}
        with patch.object(self.svc,'execute',execute),patch('service.traceback.print_exc'):
            self.svc.work()
        self.assertEqual(seen,keys)
        self.assertEqual(self.svc.status(keys[0])['state'],'done')
        self.assertEqual(self.svc.status(keys[1])['state'],'failed')
        with self.assertRaises(ValueError):self.svc.submit('nx_export',keys[1])

    def test_hash_change_before_job_start(self):
        row=self.svc.lookup(self.svc.submit('nx_program',self.src.name)['job_id']);self.src.write_bytes(b'edited')
        with self.assertRaisesRegex(ValueError,'changed'):self.svc.execute(row,self.temp)

    def test_no_credentials_or_non_https_endpoint(self):
        for url in ('http://example.invalid/mcp','https://localhost/mcp','https://root@example.invalid/mcp','https://example.invalid/mcp?a=1'):
            with self.assertRaises(ValueError):configure(self.root,self.nx,url)

    def test_install_only_selected_client(self):
        choices = {'DeepSeek': {'DeepSeek.patch.yml', 'DeepSeek.ps1'},
                   'Antigravity': {'Antigravity.json'}, 'WorkBuddy': {'WorkBuddy.json'},
                   'Doubao': {'Doubao'}, 'MCP': {'mcp.json'}, 'CLI': set()}
        names = set.union(*choices.values())
        for client, expected in choices.items():
            with self.subTest(client=client):
                root = configure(self.temp/client, self.nx, client=client)
                self.assertEqual(names.intersection(p.name for p in root.iterdir()), expected)
                self.assertTrue((root/'program.ps1').is_file())
                if client in ('WorkBuddy', 'Antigravity'):
                    project = root/'workspace'
                    install_project(root, project, client)
                    self.assertEqual((project/'.workbuddy/mcp.json').exists(), client == 'WorkBuddy')
                    self.assertEqual((project/'.agents/mcp_config.json').exists(), client == 'Antigravity')

    def test_preflight_change_does_not_start_build(self):
        from service import digest
        old = digest(self.src)
        self.src.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'after planning'):
            self.svc.submit('nx_program', self.src.name, expected_sha=old)
        with self.svc.db() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM jobs').fetchone()[0], 0)

    def test_export_needs_both_checks_and_intact_report(self):
        from service import digest
        sha = digest(self.src)
        def complete(tool, arg, state='done'):
            key = self.svc.submit(tool, arg)['job_id']
            with self.svc.db() as db:
                db.execute('UPDATE jobs SET state=?,result=? WHERE id=?',
                           (state,json.dumps({'sha256':sha}),key))
            return key
        pid = complete('nx_program', self.src.name)
        folder = self.svc.state/pid
        base = folder/'nx12-synthetic'
        base.mkdir(parents=True)
        for path in (base/'candidate.prt',folder/'copy.prt'):
            path.write_bytes(self.src.read_bytes())
        for name in ('build','check','summary'):
            (base/(name+'.json')).write_text('{}')
        report = base/'复核.md'
        report.write_text('changed')
        def export():
            key = complete('nx_export', pid)
            return self.svc.execute(self.svc.lookup(key), self.temp)
        with patch('verify_receipt.verify',return_value={}),patch('receipt.render',return_value='original'):
            with self.assertRaisesRegex(ValueError,'nx_verify'):export()
            complete('nx_verify',pid)
            with self.assertRaisesRegex(ValueError,'nx_simulate'):export()
            complete('nx_simulate',pid)
            complete('nx_verify',pid,'failed')
            with self.assertRaisesRegex(ValueError,'nx_verify'):export()
            complete('nx_verify',pid)
            with self.assertRaisesRegex(ValueError,'Report changed'):export()
            self.assertFalse(list(self.svc.out.iterdir()))
            report.write_text('original')
            result = export()
            self.assertEqual(digest(self.svc.out/result['prt']),sha)
            self.assertEqual((self.svc.out/result['report']).read_text(),'original')

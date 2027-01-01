import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bridge'))
from configure import configure
from desktop import receive
from service import Service, digest
from foreground import display_build


class DesktopTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.nx=self.root/'NX';self.runner=self.nx/'NXBIN'/'run_journal.exe'
        self.runner.parent.mkdir(parents=True);self.runner.touch()
        env=patch.dict(os.environ,WINDIR=str(self.root));env.start();self.addCleanup(env.stop)
        self.svc=Service(configure(self.root/'one',self.nx,live=True)/'local.json')

    def test_local_opt_in(self):
        quiet=Service(configure(self.root/'two',self.nx)/'local.json')
        self.assertFalse(quiet.foreground)
        self.assertFalse((quiet.config.parent/'前台自动编程.cmd').exists())
        self.assertTrue(self.svc.foreground)
        self.assertIn('desktop.py',(self.svc.config.parent/'前台自动编程.cmd').read_text('utf8'))
        with self.assertRaises(ValueError):self.svc.call('nx_program',{'filename':'a.prt','foreground':False})

    def test_receive_once(self):
        source=self.root/'a & b.prt';source.write_bytes(b'synthetic')
        self.assertEqual(receive(self.svc,source),(source.name,digest(source)))
        self.assertEqual(receive(self.svc,source),(source.name,digest(source)))
        source.write_bytes(b'changed')
        with self.assertRaises(ValueError):receive(self.svc,source)
        self.assertEqual((self.svc.inbox/source.name).read_bytes(),b'synthetic')

    def test_abort_without_completion(self):
        proc=MagicMock(pid=123,returncode=0);proc.poll.return_value=0
        with patch('foreground.subprocess.run'),patch('foreground.subprocess.Popen',return_value=proc):
            with self.assertRaisesRegex(RuntimeError,'without a verified end'):
                display_build(self.root,self.runner,self.root/'journal.py',{})

    def test_local_build_only(self):
        source=self.svc.inbox/'a.prt';source.write_bytes(b'part')
        for action in ('nx_plan','nx_analyze','nx_program'):
            with patch('service.run',side_effect=RuntimeError('stop')) as launch:
                with self.assertRaisesRegex(RuntimeError,'stop'):
                    self.svc.execute(dict(tool=action,arg=source.name,sha=digest(source)),self.root)
                self.assertEqual(launch.call_args.kwargs['foreground'],action=='nx_program')

    def test_journal_keeps_original_paths_before_regeneration(self):
        # Execute the actual post-regeneration function without importing NX.
        import ast
        from types import SimpleNamespace
        text=(Path(__file__).resolve().parents[1]/'scripts'/'ear_journal.py').read_text('utf8')
        module=ast.parse(text)
        module.body=[n for n in module.body if isinstance(n,ast.FunctionDef) and n.name=='finish']
        op=SimpleNamespace(Name='cut')
        row=dict(name='cut',has_path=True,needs_regen=False,cutting_length=12)
        scope=dict(measure_inputs=lambda *_:{'cut':10},inspect=lambda *_:{'operations':[row]},
                   findings=lambda *_:{},simulate=lambda *_:None,note=lambda *_:None,base='',os=os)
        exec(compile(module,'ear_journal.py','exec'),scope)
        before=[{'name':'cut','motion_sha256':'original'}]
        result=scope['finish'](None,None,SimpleNamespace(Modeling=None),None,[op],0,None,{},before)
        self.assertEqual(result['as_opened'],before)
        self.assertNotEqual(result['as_opened'],result['operations'])

    def test_live_volumes_match_independent_result(self):
        from foreground import check_frames
        d=self.root/'display';d.mkdir();path=d/'ipw.tsv'
        build=dict(plan={},operations=[dict(name='粗铣'),dict(name='精铣')])
        path.write_text('粗铣\t100\t68\n精铣\t68\t50\n','utf8')
        self.assertEqual(check_frames(self.root,build,[100,68,50])['count'],2)
        for vol in [[100,68,52],[100,68.1,50],[100,68,49,46]]:
            with self.assertRaises(ValueError):check_frames(self.root,build,vol)
        for data in ['精铣\t68\t50\n','粗铣\t100\t68\n精铣\t68\tNaN\n','粗铣\t100\t68\n粗铣\t68\t50\n']:
            path.write_text(data,'utf8')
            with self.assertRaises(ValueError):check_frames(self.root,build,[100,68,50])

    def test_zero_removal_trial_preserves_frame_numbering(self):
        from foreground import check_frames
        d=self.root/'display';d.mkdir();path=d/'ipw.tsv'
        plan=dict(trial_inputs_mm3=[['A',50],['B',40],['C',40]],pruned_indexes=['B'])
        build=dict(plan=plan,operations=[dict(name='A'),dict(name='C')])
        path.write_text('A\t50\t40\nB\t40\t40\nC\t40\t10\n','utf8')
        self.assertEqual(check_frames(self.root,build,[50,40,10])['count'],3)
        path.write_text('A\t50\t40\nB\t40\t38\nC\t40\t10\n','utf8')
        with self.assertRaises(ValueError):check_frames(self.root,build,[50,40,10])

    def test_nx_language_fallback_and_local_override(self):
        from nx_environment import nx_env
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(nx_env()['UGII_LANG'],'simpl_chinese')
            self.assertNotIn('UGII_LANG',os.environ)
            os.environ['UGII_LANG']='trad_chinese'
            self.assertEqual(nx_env()['UGII_LANG'],'trad_chinese')
            os.environ['NX12_CAM_LANG']='  '
            self.assertEqual(nx_env()['UGII_LANG'],'trad_chinese')
            os.environ['NX12_CAM_LANG']='simpl_chinese'
            self.assertEqual(nx_env()['UGII_LANG'],'simpl_chinese')
            self.assertEqual(os.environ['UGII_LANG'],'trad_chinese')

    def test_live_uses_same_job_language_as_journals(self):
        from nx_environment import nx_env
        proc=MagicMock(pid=123,returncode=0);proc.poll.return_value=0
        with patch.dict(os.environ,UGII_LANG='english',NX12_CAM_LANG='simpl_chinese'):
            env=nx_env(NX12_PHASE='build')
            self.assertEqual(self.svc.doctor()['nx_language'],env['UGII_LANG'])
            with patch('foreground.subprocess.run'),patch('foreground.subprocess.Popen',return_value=proc) as launch:
                with self.assertRaisesRegex(RuntimeError,'without a verified end'):
                    display_build(self.root,self.runner,self.root/'journal.py',env)
                self.assertEqual(launch.call_args.kwargs['env']['UGII_LANG'],'simpl_chinese')
            self.assertNotIn('NX12_LIVE_ACTIVE',env)
            self.assertEqual(os.environ['UGII_LANG'],'english')

    def test_live_no_overlay_but_progress_reaches_status(self):
        code=(Path(__file__).resolve().parents[1]/'scripts'/'LiveCam.cs').read_text('utf8')
        self.assertNotRegex(code,r'\b(?:Form|Label|MessageBox|Banner)\b')
        self.assertIn('live.log',code)
        jid='x'*32;d=self.svc.state/jid/'nx12-sample'/'display';d.mkdir(parents=True)
        stage='02 / 10   已生成 · 刀轨回放 : 02_六角腔'
        (d/'live.log').write_text('2000-01-01T12:34:56 '+stage+'\n','utf8')
        row=dict(tool='nx_program',state='running',result=None)
        with patch.object(self.svc,'lookup',return_value=row),patch.object(self.svc,'worker_active',return_value=True):
            self.assertEqual(self.svc.status(jid)['display'],stage)
            (d/'complete.txt').touch()
            self.assertNotIn('display',self.svc.status(jid))

    def test_console_uses_chinese_phase_without_overlay(self):
        from desktop import show
        with patch('builtins.print') as output:
            show(dict(tool='nx_program',state='running',phase='check',job_id='test'))
            self.assertEqual(output.call_args.args[:3],('编程及重开再生','进行中','重开复核'))

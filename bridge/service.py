"""Local trust boundary and durable queue shared by stdio, HTTP and CLI clients."""
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import traceback
from uuid import uuid4
from contextlib import contextmanager, closing

HERE=Path(__file__).resolve().parent
SCRIPTS=HERE.parent/'scripts'
sys.path.insert(0,str(SCRIPTS))
from review import digest
from program import valid_source, require, run, validate, screen
from job_lock import exclusive_cam
from nx_environment import nx_env, nx_language

INPUTS=('nx_plan','nx_analyze','nx_program')
POST=('nx_simulate','nx_verify','nx_export')
TOOLS=INPUTS+POST+('nx_doctor','nx_status')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def system_nx():
    # Stdio clients typically pass only a small set of environment variables.
    if sys.platform!='win32':return
    import winreg
    for hive,sub in [(winreg.HKEY_CURRENT_USER,'Environment'),(winreg.HKEY_LOCAL_MACHINE,
            r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment')]:
        try:
            with winreg.OpenKey(hive,sub) as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    k,v,_=winreg.EnumValue(key,i)
                    if k.startswith('UGII_CAM_') or k in ('SPLM_LICENSE_SERVER','UGII_BASE_DIR','UGII_LANG'):
                        os.environ.setdefault(k,os.path.expandvars(v))
        except OSError:pass


def safe_leaf(value):
    require(isinstance(value,str) and 4<len(value)<=120 and value.lower().endswith('.prt')
            and value==value.strip() and not value.startswith('.') and not Path(value).is_reserved()
            and not re.search(r'[<>:"/\\|?*\x00-\x1f]',value),'Use a single .prt filename in the inbox')
    require('已编程' not in value and value.casefold()!='测试.prt','Protected input')
    return value


def copy_new(src,dst,sha):
    require(digest(src)==sha,'Source changed')
    with src.open('rb') as f,dst.open('xb') as g:shutil.copyfileobj(f,g)
    require(digest(dst)==sha,'Copy changed')


class Service:
    def __init__(self,config):
        self.config=Path(config).resolve(strict=True)
        data=read(self.config);system_nx()
        os.environ['UGII_BASE_DIR']=str(Path(data['nx']).resolve())
        self.foreground=data.get('foreground',False)
        require(type(self.foreground) is bool,'Invalid local display setting')
        self.runner=Path(os.environ['UGII_BASE_DIR'])/'NXBIN'/'run_journal.exe'
        self.inbox=Path(data['inbox']).resolve(strict=True)
        self.state=Path(data['state']).resolve(strict=True)
        self.out=Path(data['output']).resolve(strict=True)
        roots=(self.inbox,self.state,self.out)
        require(all(p.is_dir() and not any(p.is_relative_to(q) for q in roots if p!=q) for p in roots)
                and len(set(roots))==3,'Use separate inbox, output and state directories')
        with self.db() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, tool TEXT NOT NULL,
                arg TEXT NOT NULL, sha TEXT, state TEXT NOT NULL, result TEXT, created REAL, changed REAL)''')

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.state/'queue.db',timeout=10)) as db:
            db.row_factory=sqlite3.Row
            with db:yield db

    def doctor(self):
        packages={}
        for key in ('numpy','vtk','mcp'):
            try:packages[key]=importlib.metadata.version(key)
            except importlib.metadata.PackageNotFoundError:packages[key]=None
        return dict(ready=sys.platform=='win32' and self.runner.is_file() and all(packages.values()),
                    packages=packages,nx_language=nx_language(),nx_runner=self.runner.is_file(),license='not checked until an NX job',
                    offline_only=True,accepted=False,foreground=self.foreground,worker_active=self.worker_active(),tools=list(TOOLS),input='Inbox .prt basename only')

    def input(self,name):
        path=self.inbox/safe_leaf(name)
        require(path.is_file() and not path.is_symlink() and path.resolve().parent==self.inbox
                and path.stat().st_nlink==1,'Expected one regular inbox .prt')
        require(0<path.stat().st_size<=512*1024**2,'Empty or oversized part')
        return valid_source(path)

    def lookup(self,jid):
        require(isinstance(jid,str) and re.fullmatch('[0-9a-f]{32}',jid),'Invalid job ID')
        with self.db() as db:row=db.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone()
        require(row is not None,'Unknown job ID')
        return row

    def source_job(self,jid):
        row=self.lookup(jid)
        require(row['tool']=='nx_program' and row['state']=='done','Requires a successful nx_program job ID')
        return row

    def status(self,jid):
        row=self.lookup(jid);state=row['state']
        result=dict(job_id=jid,tool=row['tool'],state=state,accepted=False,offline_only=True)
        if state in ('running','queued') and not self.worker_active():
            # A short-lived stdio client can own a Windows kill-on-close job.
            # Resume queued work on reconnect; never replay an interrupted build.
            self.wake()
        if state=='running':
            logs=list((self.state/jid).glob('nx12-*/*.log'))
            result['phase']=max(logs,key=lambda p:p.stat().st_mtime).name.split('.')[0] if logs else 'preparing'
        if state=='queued':
            with self.db() as db:
                result['ahead']=db.execute("SELECT count(*) FROM jobs WHERE state IN ('running','queued') AND rowid<(SELECT rowid FROM jobs WHERE id=?)",(jid,)).fetchone()[0]
        # The display policy comes from the workstation, never a model argument.
        if state=='running' and self.foreground and row['tool']=='nx_program':
            for log in (self.state/jid).glob('nx12-*/display/live.log'):
                if not (log.parent/'complete.txt').exists():
                    marks=[line[20:] for line in log.read_text(encoding='utf8',errors='replace').splitlines()
                           if len(line)>20 and line[20].isdigit() and ' : ' in line]
                    if marks:result['display']=marks[-1][:128]
        if row['result']:result['result']=json.loads(row['result'])
        return result

    def submit(self,tool,arg,*,expected_sha=None):
        require(tool in INPUTS+POST,'Unknown tool')
        if tool in INPUTS:sha=digest(self.input(arg))
        else:sha=json.loads(self.source_job(arg)['result'])['sha256']
        require(expected_sha is None or expected_sha==sha,'Input changed after planning')
        jid=uuid4().hex;now=time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute("SELECT id FROM jobs WHERE state IN ('queued','running') AND tool=? AND arg=? AND sha=?",(tool,arg,sha)).fetchone()
            if old:jid=old[0]
            else:
                require(db.execute("SELECT count(*) FROM jobs WHERE state='queued'").fetchone()[0]<30,'Queue full')
                db.execute("INSERT INTO jobs VALUES(?,?,?,?,'queued',NULL,?,?)",(jid,tool,arg,sha,now,now))
        return self.status(jid)

    def worker_active(self):
        import msvcrt
        with (self.state/'worker.lock').open('a+b') as f:
            f.seek(0)
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:return True
            return False  # Close releases the byte-range lock.

    def wake(self):
        env=os.environ.copy();env.pop('NX12_MCP_TOKEN',None)
        with (self.state/'worker.log').open('ab') as log:
            subprocess.Popen([sys.executable,'-B','-X','utf8',str(HERE/'service.py'),str(self.config)],
                cwd=self.state,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),close_fds=True)

    def call(self,tool,args):
        require(tool in TOOLS and type(args) is dict,'Unknown tool or invalid arguments')
        if tool=='nx_doctor':
            require(not args,'No arguments expected');return self.doctor()
        key='filename' if tool in INPUTS else 'job_id'
        require(set(args)=={key} and type(args[key]) is str,'Expected only '+key)
        if tool=='nx_status':return self.status(args[key])
        return self.submit(tool,args[key])

    def work(self,resident=False,idle_seconds=0):
        # One elected worker per queue, including across simultaneous MCP processes.
        # A second worker waits for the lock only while unclaimed work exists.
        import msvcrt
        with (self.state/'worker.lock').open('a+b') as f:
            f.seek(0)
            while True:
                try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);break
                except OSError:
                    with self.db() as db:
                        if not resident and not db.execute("SELECT 1 FROM jobs WHERE state='queued'").fetchone():return
                    time.sleep(.5)
            with self.db() as db:
                db.execute("UPDATE jobs SET state='failed',result=? WHERE state='running'",
                           (json.dumps({'error':'Interrupted worker. Check local NX before resubmitting.'}),))
            last=time.monotonic()
            while True:
                with self.db() as db:
                    db.execute('BEGIN IMMEDIATE')
                    row=db.execute("SELECT * FROM jobs WHERE state='queued' ORDER BY rowid LIMIT 1").fetchone()
                    if row:db.execute("UPDATE jobs SET state='running',changed=? WHERE id=?",(time.time(),row['id']))
                if not row:
                    if not resident or (idle_seconds and time.monotonic()-last>=idle_seconds):return
                    time.sleep(.5);continue
                job=self.state/row['id'];state='done'
                try:
                    job.mkdir()
                    for attempt in range(4):
                        try:
                            result=self.execute(row,job)
                            break
                        except RuntimeError as exc:
                            # The existing NX mutex is checked before a journal is opened.
                            # Never retry a partially executed build or a geometry failure.
                            if ('An offline CAM job is already running' not in str(exc)
                                    or attempt==3 or any(job.iterdir())):raise
                            time.sleep(5*(attempt+1))
                except Exception as exc:
                    traceback.print_exc();state='failed';result=diagnose(exc)
                last=time.monotonic()
                with self.db() as db:
                    db.execute('UPDATE jobs SET state=?,result=?,changed=? WHERE id=?',
                        (state,json.dumps(result,ensure_ascii=False,allow_nan=False),time.time(),row['id']))

    def execute(self,row,job):
        tool,arg,sha=row['tool'],row['arg'],row['sha']
        if tool in INPUTS:
            src=self.input(arg);require(digest(src)==sha,'Input changed while queued')
            path=run(src,job,self.runner,tool!='nx_program',foreground=self.foreground and tool=='nx_program')
            require(digest(src)==sha,'Input changed during job')
            if tool!='nx_program':
                plan=read(path)['plan']
                info=dict(input_sha256=sha,targets=plan['targets'],design_mm3=plan['design_mm3'],
                          stock=plan['stock'],vertical_bores=len(plan['vertical_bores']),
                          bosses=len(plan.get('bosses',[])),side_pocket=plan.get('pocket'),paths_generated=False)
                if tool=='nx_plan':info.update(machine=plan['machine'],origin=plan['origin'],
                    steps=[{k:s[k] for k in ('name','mode','diameter','vec','flute','step','pitch') if k in s} for s in plan['steps']])
                return info
            record,=job.glob('nx12-*/summary.json');base=record.parent;summary=read(record)
            require(summary['input_sha256']==sha and summary['candidate_sha256']==digest(path) and not summary['blocking'],'Record mismatch')
            return metrics(summary,read(base/'check.json'))
        src=self.source_job(arg);folder=self.state/arg
        part,=folder.glob('*.prt');record_file,=folder.glob('nx12-*/summary.json');base=record_file.parent
        require(digest(part)==sha and digest(base/'candidate.prt')==sha,'PRT changed')
        from verify_receipt import verify
        record=verify(base,part)
        if tool=='nx_verify':return dict(record,sha256=sha,live_nx=False)
        if tool=='nx_simulate':return simulate(self.runner,job,base,part,sha)
        with self.db() as db:
            for action in ('nx_verify','nx_simulate'):
                last=db.execute('SELECT state FROM jobs WHERE tool=? AND arg=? AND rowid < '
                                '(SELECT rowid FROM jobs WHERE id=?) ORDER BY rowid DESC LIMIT 1',
                                (action,arg,row['id'])).fetchone()
                require(last and last[0]=='done','Prior check missing or failed: '+action)
        # Publish only the independently verified output and its report, atomically.
        report=base/'复核.md'
        from receipt import render
        text=render(*(read(base/(name+'.json')) for name in ('build','check','summary')))
        require(report.read_text(encoding='utf8')==text,'Report changed')
        staging=self.out/('.'+row['id']);staging.mkdir()
        copy_new(part,staging/part.name,sha)
        with (staging/report.name).open('x',encoding='utf8') as f:f.write(text)
        dest=self.out/row['id'];staging.rename(dest)
        return dict(sha256=sha,prt=dest.name+'/'+part.name,report=dest.name+'/'+report.name,verified=True)


def diagnose(exc):
    message=str(exc).lower()
    for term,reason in [('no path after rest recovery','REST path still empty after recovery. No operation skipped. Inspect build.log and NX resources.'),('prior check missing or failed','Run nx_simulate and nx_verify successfully before export.'),('changed','Input or evidence changed; submit a fresh source.'),('already running','NX busy outside queue; retry after it exits.'),
                        ('license','Check NX CAM licensing locally.'),('existing cam','Input already contains CAM.'),('timeout','NX timeout; inspect local logs.'),
                        ('indexed box','Unsupported box geometry or insufficient tool reach.'),('ugii_base_dir','Check NX installation.'),
                        ('nx findings','NX findings; do not release.'),('standalone','Use a standalone metric part.')]:
        if term in message:return dict(error=reason,kind=type(exc).__name__)
    return dict(error='Check local worker and NX logs; no export approved.',kind=type(exc).__name__)


def metrics(summary,check):
    return dict(sha256=summary['candidate_sha256'],operations=len(check['operations']),
                net_mm3=summary['net_mm3'],max_sample_mm=max(summary['mesh'][k]['max_mm'] for k in ('ipw_to_target','target_to_ipw')),
                bores=len(summary['bores']),removed_mm3=summary['removed_mm3'],
                findings=[op['nx_findings'] for op in check['operations']],live_nx=True,screen_passed=True,gui_reviewed=False)


@exclusive_cam()
def simulate(runner,job,base,part,sha):
    from stock_compare import compare,bores
    folder=job/'nx12-simulation';folder.mkdir()
    copy_new(part,folder/'candidate.prt',sha)
    env=nx_env(NX12_JOB_DIR=str(folder),NX12_PHASE='check')
    with (folder/'check.runner.log').open('xb') as log:
        subprocess.run([str(runner),str(SCRIPTS/'ear_journal.py')],env=env,cwd=folder,check=True,
                       timeout=1200,stdout=log,stderr=subprocess.STDOUT)
    check=read(folder/'check.json');build=read(base/'build.json');plan=build['plan']
    if 'error' in check:raise RuntimeError(check['error'])
    result=validate(build,check)
    result.update(candidate_sha256=sha,mesh=compare(folder,dense=True),bores=bores(folder,plan),
                  design_mm3=plan['design_mm3'],target_count=len(plan['targets']))
    if 'pocket' in plan:
        from box_compare import probe_box
        result['local_box']=probe_box(folder,plan)
    if plan.get('prism'):
        from prism_compare import probe_prism
        result['local_prism']=probe_prism(folder,plan)
    require(not screen(result) and digest(folder/'candidate.prt')==sha==digest(part),'Simulation check failed')
    require(abs(result['net_mm3']-read(base/'summary.json')['net_mm3'])<.01,'Unstable final volume')
    return metrics(result,check)


if __name__=='__main__':Service(sys.argv[1]).work()

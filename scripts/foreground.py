"""Launch only a new interactive NX instance. Never attach to another window."""
from pathlib import Path
import os
import subprocess
import time


def display_build(job, runner, journal, env):
    root = runner.parent
    gui = job/'display'
    startup = gui/'startup'
    startup.mkdir(parents=True)
    csc = Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    assemblies = ['NXOpen','NXOpen.UF','NXOpen.Utilities','NXOpenUI']
    command = [str(csc),'/nologo','/codepage:65001','/platform:x64','/target:library',
               '/out:'+str(startup/'LiveCam.dll')]
    command += ['/reference:'+str(root/'managed'/(v+'.dll')) for v in assemblies]
    command.append(str(journal.with_name('LiveCam.cs')))
    with (job/'build.runner.log').open('xb') as log:
        subprocess.run(command, check=True, cwd=gui, stdout=log, stderr=subprocess.STDOUT, timeout=45)
        process = subprocess.Popen([str(root/'ugraf.exe')], cwd=gui, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT,env=dict(env,UGII_USER_DIR=str(gui),
                NX12_LIVE_ACTIVE=str(job),NX12_LIVE_JOURNAL=str(journal)))
        (gui/'pid.txt').write_text(str(process.pid))
        started = time.monotonic()
        while process.poll() is None:
            if (gui/'failed.txt').exists():
                raise RuntimeError('前台 NX 已停止，未交付。请查看 display/live.log 并仅关闭本次独立窗口。')
            if time.monotonic()-started>1800:
                raise TimeoutError('Inspect the independent NX window. No forced close or retry.')
            time.sleep(.5)
        if process.returncode or (gui/'failed.txt').exists() or not (gui/'complete.txt').exists() or (gui/'complete.txt').read_text()!=str(process.pid):
            raise RuntimeError('Foreground NX closed without a verified end of build')
        from review import digest
        saved = job/('trial.prt' if (job/'trial.json').is_file() else 'candidate.prt')
        if digest(saved) != (gui/'saved.sha256').read_text():
            raise RuntimeError('Saved part changed before the foreground window exited')


def check_frames(job, build, volumes):
    """Match live in-process workpiece frames against independent regeneration."""
    from review import digest
    path = job/'display'/'ipw.tsv'
    rows = [line.split('\t') for line in path.read_text(encoding='utf-8-sig').splitlines()]
    steps = [op['name'] for op in build['operations']]
    trial = build['plan'].get('trial_inputs_mm3')
    names = [name for name,_ in trial] if trial else steps
    if len(volumes)!=len(steps)+1 or [row[0] for row in rows]!=names or not steps:
        raise ValueError('Missing or reordered live frames')
    retained = 0
    for row in rows:
        name, before, after = row
        removed = name in build['plan'].get('pruned_indexes', [])
        if not removed and (retained>=len(steps) or steps[retained]!=name):
            raise ValueError('Unexpected live operation: '+name)
        end = retained if removed else retained+1
        if not (abs(float(before)-volumes[retained])<.01 and abs(float(after)-volumes[end])<.01):
            raise ValueError('Live IPW differs from regeneration: '+name)
        retained = end
    if retained!=len(steps):
        raise ValueError('Incomplete live IPW evidence')
    return dict(count=len(rows), sha256=digest(path))

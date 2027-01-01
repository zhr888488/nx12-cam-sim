"""Interactive local entry point. Never accept arbitrary paths over MCP."""
from pathlib import Path
import sys
from pipeline import run_pipeline
from service import Service, safe_leaf, copy_new, digest, require


def receive(svc, source):
    name = safe_leaf(source.name)
    require(source.is_file() and not source.is_symlink() and source.stat().st_nlink == 1
            and 0 < source.stat().st_size <= 512 * 1024**2, '请选择单个独立的本地 PRT 文件。')
    require(not any(source.resolve().is_relative_to(d) for d in (svc.state, svc.out)),
            '不能使用任务记录或交付目录中的副本。')
    target = svc.inbox / name
    sha = digest(source)
    if not target.exists():
        copy_new(source, target, sha)
    require(digest(svc.input(name)) == sha, '收件中已有不同内容的同名文件，请先检查，不会覆盖。')
    return name, sha


def show(row):
    labels = {'nx_plan':'几何预检', 'nx_program':'编程及重开再生', 'nx_simulate':'独立仿真',
              'nx_verify':'复算记录', 'nx_export':'导出副本'}
    state = {'running':'进行中', 'queued':'排队', 'done':'完成', 'failed':'失败'}
    phases = {'preparing':'准备中', 'plan':'工艺预检', 'build':'生成刀路', 'snapshot':'核对试切',
              'prune':'清理空切分度', 'check':'重开复核'}
    phase = row.get('phase', '')
    print(labels[row['tool']], state.get(row['state'],row['state']),
          row.get('display') or phases.get(phase, phase), row['job_id'], flush=True)


def main(config):
    from tkinter import Tk, filedialog
    svc = Service(config)
    require(svc.foreground, '请用 --live 配置本地前台模式。')
    root = Tk()
    root.withdraw()
    try:
        filename = filedialog.askopenfilename(parent=root, title='选择未编程的毫米制零件 · 仅离线仿真',
            initialdir=str(svc.inbox.parent.parent), filetypes=[('NX 零件','*.prt')])
    finally:
        root.destroy()
    if not filename:
        return
    name, sha = receive(svc, Path(filename))
    print('将打开独立 NX 窗口，请勿编辑或关闭。窗口退出后仍需等待后台仿真和复核。',flush=True)
    result = run_pipeline(svc, name, show, interval=2, source_sha=sha)
    print('离线仿真初筛通过，仍待人工验收。\n',svc.out/result['prt'],'\n',svc.out/result['report'])


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except (OSError, ImportError, RuntimeError, ValueError) as exc:
        sys.exit('任务停止：'+str(exc))

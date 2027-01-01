"""Write local launch configurations, not user/global client settings."""
import argparse
import json
import os
from pathlib import Path
import sys
import subprocess
from urllib.parse import urlsplit
from service import system_nx, HERE


CLIENTS = ('WorkBuddy', 'Antigravity', 'DeepSeek', 'Doubao', 'MCP', 'CLI', 'All')


def configure(root, nx, remote=None, client='All', live=False):
    if client not in CLIENTS:
        raise ValueError('Unknown client')
    root=Path(root).resolve();nx=Path(nx).resolve()
    if not (nx/'NXBIN'/'run_journal.exe').is_file():raise ValueError('Expected NX12 installation root')
    if remote:
        u=urlsplit(remote)
        if (u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment
             or u.hostname in ('localhost','127.0.0.1','::1') or not u.path.endswith('/mcp')):
            raise ValueError('Supply an approved external HTTPS endpoint ending /mcp without credentials')
    root.mkdir(exist_ok=True,parents=True)
    def put(name,data):
        owner = name.split('/')[0].split('.')[0]
        if name == 'mcp.json':
            owner = 'MCP'
        if owner in CLIENTS and client not in ('All', owner):
            return
        f=root/name;f.parent.mkdir(exist_ok=True,parents=True)
        if not isinstance(data,str):data=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
        if f.exists() and f.read_text(encoding='utf8')==data:return
        with f.open('x',encoding='utf8') as fp:fp.write(data)
    config=dict(nx=str(nx))
    if live:config['foreground']=True
    for field,folder in [('inbox','收件'),('output','交付'),('state','运行记录')]:
        target=root/folder;target.mkdir(exist_ok=True);config[field]=str(target)
    put('local.json',config)
    args=['-B','-X','utf8',str(Path(__file__).with_name('gateway.py').resolve()),'--config',str(root/'local.json')]
    command=str(Path(sys.executable).absolute())
    stdio=dict(command=command,args=args+['stdio'])
    put('WorkBuddy.json',dict(mcpServers=dict(nx12cam=dict(type='stdio',**stdio))))
    put('Antigravity.json',dict(mcpServers=dict(nx12cam=stdio)))
    put('mcp.json',dict(mcpServers=dict(nx12cam=stdio)))
    dsh=[dict(id='mcp-nx12cam',name='@deepseek-ai/dsh-mcp-client',config=dict(serverName='nx12cam',
            transport='stdio',toolCallTimeoutMs=60000,failOnStartupError=True,**stdio))]
    # JSON flow syntax is valid YAML. Cordis uses a list, not a mcpServers map.
    put('DeepSeek.patch.yml',dsh)
    qp=lambda s:"'"+s.replace("'","''")+"'"
    put('nx12.ps1','& '+ ' '.join(qp(x) for x in [command,*args])+' @args\nexit $LASTEXITCODE\n')
    desc='从工作站收件箱生成可编辑的 NX12 CAM 零件并检查材料去除。仅限离线仿真。'
    display=dict(displayName={'zh':'NX12 离线编程','en':'NX12 Offline CAM'},
                 displayDescription={'zh':desc,'en':'Generate and check an editable offline CAM part.'})
    put('Doubao/插件/plugin.json',dict(name='nx12cam',version='1.0.0',description=desc,
        extensions={'com.doubao':dict(**display,mcpServers={'nx12cam':display})}))
    put('Doubao/插件/mcp.json',dict(mcpServers=dict(nx12cam=dict(type='streamable-http',
        url=remote or 'https://nx12.example.invalid/mcp'))))
    put('DeepSeek.ps1',"& dsh --patch (Join-Path $PSScriptRoot 'DeepSeek.patch.yml') @args\nexit $LASTEXITCODE\n")
    put('启动任务队列.cmd','@echo off\nchcp 65001 >nul\n'+subprocess.list2cmdline([command,*args,'worker']).replace('%','%%')+'\n')
    if live:
        picker=[command,'-B','-X','utf8',str(HERE/'desktop.py'),str(root/'local.json')]
        put('前台自动编程.cmd','@echo off\nsetlocal DisableDelayedExpansion\nchcp 65001 >nul\n'+
            subprocess.list2cmdline(picker).replace('%','%%')+'\nset rc=%errorlevel%\npause\nexit /b %rc%\n')
    put('program.ps1','& '+' '.join(qp(x) for x in [command,'-B','-X','utf8',str(HERE/'pipeline.py'),str(root/'local.json')])+' @args\nexit $LASTEXITCODE\n')
    put('Doubao/插件/skills/nx12-cam/SKILL.md','''---
name: nx12-cam
description: 通过 nx12cam MCP 在指定工作站预检、离线编程、复核和导出 NX12 PRT。
metadata:
  display_name: NX12 离线编程
  display_description: 在工作站生成可编辑 PRT 并检查材料去除
---
用户先把原始毫米零件放到工作站收件目录。只用用户给出的文件名，不上传文件或传磁盘路径。
用 nx_doctor 检查，nx_plan 预检。明确要求编程时再调用 nx_program。每次保存返回的 job_id，用 nx_status 轮询该 ID，未完成不要重复提交。
用成功的编程 ID 调 nx_simulate（重新仿真）、nx_verify（复核）、nx_export（导出）；分别轮询各自的任务 ID。失败就停止，报告失败项。
只返回工作站交付目录的相对路径和测量值。不能将自动初筛称为整机验收。不生成 NC，不上机。
''')
    return root


def install_project(root, project, client='All'):
    # Never replace unrelated user configuration or synthesize a global install.
    for name,rel in [('WorkBuddy.json','.workbuddy/mcp.json'),('Antigravity.json','.agents/mcp_config.json')]:
        if client not in ('All',Path(name).stem):continue
        file=Path(project)/rel;file.parent.mkdir(exist_ok=True,parents=True)
        content=(root/name).read_bytes()
        if file.exists() and file.read_bytes()==content:continue
        with file.open('xb') as f:f.write(content)


if __name__=='__main__':
    system_nx();p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory',type=Path);p.add_argument('--nx',default=os.environ.get('UGII_BASE_DIR'))
    p.add_argument('--client', choices=CLIENTS, default='All')
    p.add_argument('--live',action='store_true',help='Show builds in a separate local NX desktop window')
    p.add_argument('--https',help='Approved private reverse proxy endpoint for Doubao')
    p.add_argument('--project',type=Path,help='Create new WorkBuddy and Antigravity workspace files')
    a=p.parse_args()
    if not a.nx:p.error('Set UGII_BASE_DIR or --nx')
    if a.project and a.client not in ('WorkBuddy','Antigravity','All'):
        p.error('--project applies to WorkBuddy or Antigravity only')
    if a.https and a.client not in ('Doubao','All'):
        p.error('--https is for the Doubao template only')
    root=configure(a.directory,a.nx,a.https,a.client,a.live)
    if a.project:install_project(root,a.project,a.client)
    print(root)

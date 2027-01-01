"""Run using the bridge virtual environment. Never print application logs to MCP stdout."""
import argparse
import hmac
import json
import os
from pathlib import Path
import sys
from service import Service,TOOLS,INPUTS


def make_server(svc,port):
    from mcp.server.fastmcp import FastMCP
    m=FastMCP('nx12cam',host='127.0.0.1',port=port,stateless_http=True,json_response=True,
        log_level='WARNING',instructions='Offline NX12 CAM only. Use the inbox filename. Poll nx_status with job_id. '
        'Run nx_simulate, nx_verify and nx_export in order with the original program ID; wait for done after each. Never infer machine safety.')
    def call(name,**args):
        try:return svc.call(name,args)
        except (OSError,ValueError,RuntimeError) as e:
            raise ValueError(str(e) if isinstance(e,ValueError) else 'Local service unavailable; check worker logs') from None

    @m.tool()
    def nx_doctor()->dict[str,object]:
        """检查本地 NX12 和 Python 环境，不启动 NX，不验证许可。"""
        return call('nx_doctor')

    @m.tool()
    def nx_analyze(filename:str)->dict[str,object]:
        """从收件箱独立毫米 .prt 识别支持的实体/包围盒/孔/凸台。仅传文件名；异步返回 job_id。"""
        return call('nx_analyze',filename=filename)

    @m.tool()
    def nx_plan(filename:str)->dict[str,object]:
        """按收件箱里的 .prt 文件名预检，输出机床、毛坯、刀具和工序提案，不生刀路。轮询 nx_status。"""
        return call('nx_plan',filename=filename)

    @m.tool()
    def nx_program(filename:str)->dict[str,object]:
        """明确要求编程时，对收件箱文件名提交异步离线编程、重开再生和 IPW 检查。保留此 job_id。"""
        return call('nx_program',filename=filename)

    @m.tool()
    def nx_status(job_id:str)->dict[str,object]:
        """查询任务。queued/running 时等 5 至 15 秒再查；done/failed 为终态。done 不代表上机验收。"""
        return call('nx_status',job_id=job_id)

    @m.tool()
    def nx_simulate(job_id:str)->dict[str,object]:
        """传已成功的 nx_program ID，在新 NX 进程重开副本、再生、重测 IPW。返回新任务 ID，不是整机仿真。"""
        return call('nx_simulate',job_id=job_id)

    @m.tool()
    def nx_verify(job_id:str)->dict[str,object]:
        """传已成功的 nx_program ID，复算 PRT 哈希、刀轨记录、网格和孔检查。异步，不另启动 NX。"""
        return call('nx_verify',job_id=job_id)

    @m.tool()
    def nx_export(job_id:str)->dict[str,object]:
        """传已成功的 nx_program ID。nx_simulate 和 nx_verify 均成功后将可编辑 PRT 和报告另存至执行端交付目录。只返回相对路径，不发 NC。"""
        return call('nx_export',job_id=job_id)
    return m


async def stateless_tools(m,svc,req):
    """2026-07-28 Streamable HTTP subset used by the Doubao plugin; SDK v1 handles older clients."""
    from starlette.responses import JSONResponse
    from starlette.concurrency import run_in_threadpool
    protocol='2026-07-28';prefix='io.modelcontextprotocol/'
    rid=None
    def error(code,message,status=400):
        return JSONResponse(dict(jsonrpc='2.0',id=rid,error=dict(code=code,message=message)),status)
    try:data=await req.json()
    except ValueError:return error(-32700,'Parse error')
    if not isinstance(data,dict) or data.get('jsonrpc')!='2.0' or type(data.get('id')) not in (str,int):
        return error(-32600,'Expected a JSON-RPC request')
    rid=data['id'];method=data.get('method');params=data.get('params',{})
    if not isinstance(method,str) or method!=req.headers.get('mcp-method') or not isinstance(params,dict):
        return error(-32600,'MCP method mismatch')
    meta=params.get('_meta')
    if (not isinstance(meta,dict) or meta.get(prefix+'protocolVersion')!=protocol
            or not isinstance(meta.get(prefix+'clientCapabilities'),dict)):
        return error(-32602,'Expected per-request MCP metadata')
    result={'resultType':'complete','_meta':{prefix+'serverInfo':dict(name='nx12cam',version='1.0.0')}}
    if method in ('server/discover','tools/list'):
        result.update(cacheScope='private',ttlMs=60000)
        if method=='server/discover':
            result.update(supportedVersions=[protocol],capabilities={'tools':{}},instructions=m.instructions)
        else:
            result.update(tools=[t.model_dump(mode='json',by_alias=True,exclude_none=True) for t in await m.list_tools()])
    elif method=='tools/call':
        name=params.get('name')
        if name not in TOOLS or name!=req.headers.get('mcp-name'):return error(-32602,'Unknown tool or name mismatch')
        try:
            value=await run_in_threadpool(svc.call,name,params.get('arguments',{}))
            result.update(isError=False,structuredContent=value,content=[dict(type='text',text=json.dumps(value,ensure_ascii=False))])
        except Exception as e:
            message=str(e) if isinstance(e,ValueError) else 'Local job unavailable'
            result.update(isError=True,content=[dict(type='text',text=message)])
    elif method!='ping':return error(-32601,'Method not found',200)
    return JSONResponse(dict(jsonrpc='2.0',id=rid,result=result),headers={'Cache-Control':'no-store'})


def http_app(m,svc,token):
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    if not token.isascii() or not token.isprintable() or len(token)<32 or ' ' in token:
        raise ValueError('Set NX12_MCP_TOKEN to a random ASCII bearer value (32+ characters)')
    app=m.streamable_http_app()

    async def rest(req):
        try:
            data=await req.json()
            if not isinstance(data,dict):raise ValueError('Expected an object')
            return JSONResponse(svc.call(req.path_params['tool'],data))
        except ValueError as e:return JSONResponse({'error':str(e)},status_code=400)
        except Exception:return JSONResponse({'error':'Local job unavailable'},status_code=503)
    app.router.routes.append(Route('/api/{tool}',rest,methods=['POST']))

    async def guarded(scope,receive,send):
        if scope['type']=='http':
            headers=dict(scope['headers'])
            hosts={('127.0.0.1:'+str(m.settings.port)).encode(),('localhost:'+str(m.settings.port)).encode()}
            if headers.get(b'host') not in hosts or b'origin' in headers:
                return await JSONResponse({'error':'untrusted origin'},403)(scope,receive,send)
            if not hmac.compare_digest(headers.get(b'authorization',b''),b'Bearer '+token.encode('ascii')):
                return await JSONResponse({'error':'invalid authorization'},401,headers={'WWW-Authenticate':'Bearer'})(scope,receive,send)
            if scope['method']=='POST':
                size=headers.get(b'content-length',b'')
                if not size.isdigit() or len(size)>6 or int(size)>65536:
                    return await JSONResponse({'error':'Content-Length required, limit 64 KiB'},413)(scope,receive,send)
                if scope['path']=='/mcp' and headers.get(b'mcp-protocol-version')==b'2026-07-28':
                    from starlette.requests import Request
                    response=await stateless_tools(m,svc,Request(scope,receive))
                    return await response(scope,receive,send)
        return await app(scope,receive,send)
    return guarded


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',required=True,type=Path)
    p.add_argument('action',choices=['stdio','http','resume','worker',*TOOLS]);p.add_argument('argument',nargs='?')
    p.add_argument('--port',type=int,default=18632)
    p.add_argument('--idle-seconds',type=int,default=0)
    a=p.parse_args();svc=Service(a.config)
    if a.action=='resume':svc.wake();return
    if a.action=='worker':
        print('NX12 local queue worker. Leave open during client sessions. Ctrl+C only when idle.',flush=True)
        try:svc.work(resident=True,idle_seconds=a.idle_seconds)
        except KeyboardInterrupt:pass
        return
    if a.action in TOOLS:
        args={} if a.argument is None else {'filename' if a.action in INPUTS else 'job_id':a.argument}
        print(json.dumps(svc.call(a.action,args),ensure_ascii=False));return
    m=make_server(svc,a.port)
    if a.action=='stdio':m.run(transport='stdio')
    else:
        import uvicorn
        app=http_app(m,svc,os.environ.pop('NX12_MCP_TOKEN',''))
        uvicorn.run(app,host='127.0.0.1',port=a.port,proxy_headers=False,access_log=False,log_level='warning')


if __name__=='__main__':main()


"""Exercise generated launch entries via official Python SDK. No model/API key needed."""
import asyncio
from pathlib import Path
import secrets
import socket
import sys
import httpx
import uvicorn
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from service import Service,TOOLS,INPUTS,read
from gateway import make_server,http_app


async def invoke(streams,tool,value):
    async with ClientSession(*streams[:2]) as session:
        init=await session.initialize()
        tools=(await session.list_tools()).tools
        assert {t.name for t in tools}==set(TOOLS)
        args={} if value is None else {'filename' if tool in INPUTS else 'job_id':value}
        response=await session.call_tool(tool,args)
        assert not response.isError and isinstance(response.structuredContent,dict),response.content
        print(init.protocolVersion, len(tools),tool,response.structuredContent,flush=True)
        return response.structuredContent


async def main(root,client,tool='nx_doctor',value=None):
    if client!='http':
        entry=read(root/(client+'.json'))['mcpServers']['nx12cam']
        async with stdio_client(StdioServerParameters(command=entry['command'],args=entry['args'])) as streams:
            return await invoke(streams,tool,value)
    svc=Service(root/'local.json');token=secrets.token_urlsafe(40)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];url='http://127.0.0.1:'+str(port)
        app=http_app(make_server(svc,port),svc,token)
        server=uvicorn.Server(uvicorn.Config(app,log_level='error',access_log=False,proxy_headers=False))
        task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if task.done():await task;raise RuntimeError('HTTP did not start')
                await asyncio.sleep(.05)
            async with httpx.AsyncClient(trust_env=False) as c:
                assert (await c.post(url+'/api/nx_doctor',json={})).status_code==401
                assert (await c.post(url+'/mcp',json={})).status_code==401
                c.headers['authorization']='Bearer '+token
                assert (await c.post(url+'/api/nx_doctor',json={},headers={'Origin':'https://example.invalid'})).status_code==403
                assert (await c.post(url+'/api/nx_doctor',json={})).json()['ready']
                assert (await c.post(url+'/api/nx_program',json={'filename':'测试.prt'})).status_code==400
                # No handshake in the 2026 HTTP protocol. Exercise the same eight tools.
                for method in ('server/discover','tools/list','tools/call'):
                    headers={'MCP-Protocol-Version':'2026-07-28','Mcp-Method':method}
                    params={'_meta':{'io.modelcontextprotocol/protocolVersion':'2026-07-28',
                                     'io.modelcontextprotocol/clientCapabilities':{}}}
                    if method=='tools/call':
                        params.update(name='nx_doctor',arguments={});headers['Mcp-Name']='nx_doctor'
                    data=dict(jsonrpc='2.0',method=method,id=1,params=params)
                    r=await c.post(url+'/mcp',headers=headers,json=data);r.raise_for_status()
                    result=r.json()['result'];assert result['resultType']=='complete'
                    if method=='tools/list':assert len(result['tools'])==8
                    if method=='tools/call':assert result['structuredContent']['ready']
                print('2026-07-28 HTTP discovery/list/call OK',flush=True)
                async with streamable_http_client(url+'/mcp',http_client=c) as streams:
                    return await invoke(streams,tool,value)
        finally:
            server.should_exit=True;await task

if __name__=='__main__':asyncio.run(main(Path(sys.argv[1]),*sys.argv[2:]))


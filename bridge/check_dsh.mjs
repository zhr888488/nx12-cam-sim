// Exercise the installed DSH client plugin, not an LLM or any account.
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const [file,tool='nx_doctor',arg]=process.argv.slice(2);
const plugin=process.env.DSH_MCP_PLUGIN || path.join(process.env.APPDATA,'npm/node_modules/@deepseek-ai/dsh/node_modules/@deepseek-ai/dsh-mcp-client/lib/index.js');
const {apply,Config}=await import(pathToFileURL(plugin).href);
const [entry]=JSON.parse(fs.readFileSync(file,'utf8'));
const config=Config(entry.config), tools=new Map(), dispose=[];
const ctx={root:{},get:()=>undefined,logger:console,effect(fn){dispose.push(fn())},
  tools:{register(t){tools.set(t.name,t);return ()=>tools.delete(t.name)}}};
try {
  await apply(ctx,config);
  assert.equal(tools.size,8);
  const t=tools.get('mcp__nx12cam__'+tool);
  const params=arg?{[t.parameters.required[0]]:arg}:{};
  const result=await t.execute(params,{signal:AbortSignal.timeout(30000)});
  console.log(JSON.stringify(result.structuredContent??JSON.parse(result.content[0].text)));
} finally {for (const fn of dispose.reverse()) await fn()}


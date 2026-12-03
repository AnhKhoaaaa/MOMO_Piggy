import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {test,after} from 'node:test';
const load=createRequire(import.meta.url),ts=load('typescript');
const old=load.extensions['.ts'],originalFetch=globalThis.fetch;
load.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {request,configureApi}=load(fileURLToPath(new URL('../src/core/api/client.ts',import.meta.url)));
configureApi({mode:'live',baseUrl:'https://example.test/api/v1',sessionProtection:true});
const ok=()=>new Response('{}',{status:200});
test('first parallel requests bootstrap once and always send cookies',async()=>{
 const calls=[];
 globalThis.fetch=async(url,opts)=>{calls.push(url);assert.equal(opts.credentials,'include');return ok();};
 await Promise.all([request('GET','/planner/sessions/safe/state'),request('GET','/planner/sessions/safe/chat')]);
 assert.equal(calls.filter(x=>x.endsWith('/access')).length,1);
 assert.equal(calls.length,3);
});
test('legacy inaccessible session gets a new ID, including body endpoint',async()=>{
 const calls=[];
 globalThis.fetch=async(url,opts)=>{
  calls.push({url,opts});
  return url.endsWith('/sessions/legacy/access')?new Response('{}',{status:403,headers:{'X-Piggy-Session-Reset':'1'}}):ok();
 };
 await request('GET','/planner/sessions/legacy/state');
 const newId=calls[1].url.match(/sessions\/([^/]+)\/access/)[1];
 assert.notEqual(newId,'legacy');assert.equal(newId.length,32);
 assert.ok(calls[2].url.includes(newId));
 await request('POST','/planner/suitability/assess',{body:{sessionId:'legacy'}});
 assert.equal(JSON.parse(calls.at(-1).opts.body).session_id,newId);
});
test('429 bootstrap is surfaced and does not create retry storm',async()=>{
 let calls=0;
 globalThis.fetch=async()=>{calls++;return new Response('{"detail":"busy"}',{status:429});};
 await assert.rejects(request('GET','/planner/sessions/busy/state'),e=>e.status===429);
 assert.equal(calls,1);
});
after(()=>{globalThis.fetch=originalFetch;load.extensions['.ts']=old;});

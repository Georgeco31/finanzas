/** Real TLS → Next BFF → FastAPI → Agno 3.1.8, temporary fixture only. */
import {test} from 'node:test';
import assert from 'node:assert/strict';
import https from 'node:https';
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {SSEParser} from '../src/lib/sse';
const configPath=process.env.FINANZAS_FIXTURE_JSON;
if(!configPath)throw new Error('FINANZAS_FIXTURE_JSON must identify the disposable fixture');
const fixture=JSON.parse(fs.readFileSync(configPath,'utf8')) as {root:string;certificate:string;ca:string;schema:number;legacy_ids:string[]};
if(!path.basename(fixture.root).startsWith('finanzas-phase5-')||fixture.schema!==5)throw new Error('Refusing non-fixture persistence');
const origin=process.env.FINANZAS_WEB_ORIGIN||'https://localhost:3000';const ca=fs.readFileSync(fixture.ca);
const base='/api/agents/finanzas-ai/conversations';
type Client={cookie:string;csrf:string};type Result={status:number;headers:import('node:http').IncomingHttpHeaders;body:string;json:()=>Record<string,unknown>};
const alice:Client={cookie:'',csrf:''},bob:Client={cookie:'',csrf:''};
async function raw(route:string,client:Client,method='GET',data?:unknown,extra:Record<string,string>={}){
 return new Promise<import('node:http').IncomingMessage>((resolve,reject)=>{
  const body=method==='GET'?undefined:JSON.stringify(data||{});
  const request=https.request(new URL(route,origin),{ca,rejectUnauthorized:true,family:4,method,headers:{...(client.cookie?{Cookie:client.cookie}:{}),...(body?{'Content-Type':'application/json',Origin:origin,'X-CSRF-Token':client.csrf,'Content-Length':String(Buffer.byteLength(body))}:{}),...extra}},resolve);
  request.on('error',reject);request.end(body);
 });
}
async function call(route:string,client:Client,method='GET',data?:unknown,extra:Record<string,string>={}):Promise<Result>{
 const res=await raw(route,client,method,data,extra);const chunks:Buffer[]=[];for await(const chunk of res)chunks.push(Buffer.from(chunk));
 const cookie=res.headers['set-cookie']?.find(c=>c.startsWith('__Host-finanzas_session='));if(cookie)client.cookie=cookie.split(';')[0];
 const body=Buffer.concat(chunks).toString();const json=()=>JSON.parse(body);if(body&&body[0]==='{'){const value=json();if(value.csrf_token)client.csrf=value.csrf_token;}
 return {status:res.statusCode||0,headers:res.headers,body,json};
}
async function settle(sid:string,rid:string,timeout=10000){const end=Date.now()+timeout;while(Date.now()<end){const r=await call(`${base}/${sid}/runs/${rid}`,alice);assert.equal(r.status,200);const v=r.json();if(['completed','failed','cancelled','unrecoverable'].includes(String(v.state)))return v;await new Promise(r=>setTimeout(r,50));}throw new Error('Fixture run did not settle');}
const key=()=>crypto.randomUUID();
const metrics:Record<string,unknown>={tls_verified:true,production_mock_routes:false};
test('Controlled full-stack integration',async t=>{
 let asid='',bsid='',rid='',content='';
 await t.test('anonymous navigation, CSRF and real registration for two users',async()=>{
  assert.equal((await call('/',alice)).status,307);assert.equal((await call('/api/auth/me',alice)).status,401);
  for(const [n,c] of [['alice',alice],['bob',bob]] as const){const csrf=await call('/api/auth/csrf',c);assert.equal(csrf.status,200);const value=csrf.headers['set-cookie']?.join(';')||'';for(const flag of ['Secure','HttpOnly','SameSite=strict','Path=/'])assert.ok(value.toLowerCase().includes(flag.toLowerCase()));
   const r=await call('/api/auth/register',c,'POST',{email:`${n}-${Date.now()}@phase5.test`,password:'Frase controlada de prueba 2026'});assert.equal(r.status,201,r.body);assert.ok(c.csrf);}
  assert.equal((await call('/api/auth/me',alice)).status,200);
  assert.equal((await call(base,alice,'POST',{name:'bad'},{Origin:'https://evil.test','Idempotency-Key':key()})).status,403);
  assert.equal((await call(base,alice,'POST',{name:'bad'},{'X-CSRF-Token':'bad','Idempotency-Key':key()})).status,403);
 });
 await t.test('owned creation, stable creation idempotency and seven legacy histories denied',async()=>{
  const id=key();const a=await call(base,alice,'POST',{name:'Análisis de prueba'},{'Idempotency-Key':id});assert.equal(a.status,201,a.body);asid=String(a.json().session_id);
  const repeated=await call(base,alice,'POST',{name:'Análisis de prueba'},{'Idempotency-Key':id});assert.equal(repeated.status,200);assert.equal(repeated.json().session_id,asid);
  const b=await call(base,bob,'POST',{name:'Solo Bob'},{'Idempotency-Key':key()});assert.equal(b.status,201,b.body);bsid=String(b.json().session_id);
  for(const c of [alice,bob])for(const legacy of fixture.legacy_ids)assert.equal((await call(`${base}/${legacy}`,c)).status,404);
  const list=await call(base,bob);assert.ok(!list.body.includes(asid));assert.equal((await call(`${base}/${asid}`,bob)).status,404);
  assert.equal((await call(`${base}/${asid}`,bob,'PATCH',{name:'Intrusión'})).status,404);assert.equal((await call(`${base}/${asid}`,bob,'DELETE')).status,404);
 });
 await t.test('rename and repeatable logical deletion',async()=>{
  assert.equal((await call(`${base}/${asid}`,alice,'PATCH',{name:'Interés compuesto'})).status,200);
  assert.equal((await call(`${base}/${bsid}`,bob,'DELETE')).status,204);assert.equal((await call(`${base}/${bsid}`,bob,'DELETE')).status,204);
  assert.equal((await call(`${base}/${bsid}`,bob)).status,404);
 });
 await t.test('progressive SSE through BFF, TCP disconnect, cursor replay and no duplicated agent run',async()=>{
  const before=fs.existsSync(path.join(fixture.root,'invocations'))?fs.readFileSync(path.join(fixture.root,'invocations'),'utf8').trim().split('\n').length:0;
  const id=key();const start=await call(`${base}/${asid}/runs`,alice,'POST',{message:'HERRAMIENTA_CONTROLADA'},{'Idempotency-Key':id});assert.equal(start.status,202,start.body);rid=String(start.json().run_id);
  const requestTime=Date.now();const res=await raw(`${base}/${asid}/runs/${rid}/events`,alice);assert.equal(res.statusCode,200);assert.equal(res.headers['x-accel-buffering'],'no');
  let cursor=-1;let firstContent=0;const seen:Record<string,unknown>[]=[];
  const parser=new SSEParser(f=>{const d=JSON.parse(f.data);cursor=d.event_id;seen.push(d);if(d.type==='content'){content+=d.delta;if(!firstContent)firstContent=Date.now();}});
  for await(const chunk of res){parser.feed(Buffer.from(chunk));if(firstContent){res.destroy();break;}}
  assert.ok(firstContent);assert.ok(firstContent-requestTime<1500,'SSE was buffered');
  assert.equal((await call(`${base}/${asid}/runs/${rid}/recover`,alice,'POST')).status,202);
  assert.equal((await call(`${base}/${asid}/runs/${rid}`,bob)).status,404);assert.equal((await call(`${base}/${asid}/runs/${rid}/cancel`,bob,'POST')).status,404);
  const replay=await raw(`${base}/${asid}/runs/${rid}/events`,alice,'GET',undefined,{'Last-Event-ID':String(cursor)});const ids:number[]=[];
  const p=new SSEParser(f=>{const d=JSON.parse(f.data);ids.push(d.event_id);seen.push(d);if(d.type==='content')content+=d.delta;if(d.type==='snapshot')content=d.content;});
  for await(const chunk of replay)p.feed(Buffer.from(chunk));p.finish();assert.ok(ids.every(i=>i>cursor));assert.equal(new Set(ids).size,ids.length);
  const final=await settle(asid,rid);assert.equal(final.state,'completed');assert.equal(final.verified,true);assert.equal(final.events_complete,true);assert.equal(final.content,content);
  const saved=(await call(`${base}/${asid}`,alice)).json().messages as {role:string;content:string}[];assert.equal(saved.at(-1)?.content,content);
  assert.ok(seen.some(e=>e.type==='tool'));assert.ok(!JSON.stringify(seen).includes('TOOL_PRIVATE_DETAILS'));assert.ok(!JSON.stringify(seen).includes('tool_args'));
  assert.equal(fs.readFileSync(path.join(fixture.root,'invocations'),'utf8').trim().split('\n').length,before+1);
  const repeated=await call(`${base}/${asid}/runs`,alice,'POST',{message:'HERRAMIENTA_CONTROLADA'},{'Idempotency-Key':id});assert.equal(repeated.json().run_id,rid);
  metrics.progressive_first_content_ms=firstContent-requestTime;metrics.replayed_events=ids.length;metrics.agent_invocations_for_disconnect=1;
 });
 await t.test('confirmed cancellation and sanitized remote failure',async()=>{
  const a=await call(`${base}/${asid}/runs`,alice,'POST',{message:'BLOQUEO_CONTROLADO'},{'Idempotency-Key':key()});assert.equal(a.status,202,a.body);const id=String(a.json().run_id);
  await new Promise(r=>setTimeout(r,150));const cancelled=await call(`${base}/${asid}/runs/${id}/cancel`,alice,'POST');assert.equal(cancelled.status,202);assert.ok(['cancelling','cancelled'].includes(String(cancelled.json().state)));
  const wait=Date.now();metrics.cancellation_ack_state=cancelled.json().state;assert.equal((await settle(asid,id,30000)).state,'cancelled');metrics.cancellation_wait_ms=Date.now()-wait;
  const b=await call(`${base}/${asid}/runs`,alice,'POST',{message:'FALLO_CONTROLADO'},{'Idempotency-Key':key()});assert.equal(b.status,202,b.body);const failed=await settle(asid,String(b.json().run_id));assert.equal(failed.state,'failed');
  const events=await call(`${base}/${asid}/runs/${b.json().run_id}/events`,alice);assert.ok(!events.body.includes('PRIVATE_FIXTURE_SECRET'));assert.ok(!events.body.includes('Traceback'));
 });
 await t.test('expired technical journal returns 410 but final content remains accessible',async()=>{
  const code="from pathlib import Path;import sys;from apps.backend.auth import Settings,connection;from apps.backend.run_service import RunService;s=Settings(db_path=Path(sys.argv[1])/'app.db');r=RunService(s,connection,lambda:None);\nwith connection(s) as db:db.execute('UPDATE message_runs SET terminal_at=? WHERE run_id=?',(int(r.clock())-604801,sys.argv[2]))\nr.cleanup()";
  const result=spawnSync(path.resolve('../../.venv/bin/python'),['-B','-c',code,fixture.root,rid],{cwd:path.resolve('../..'),env:{...process.env,PYTHONDONTWRITEBYTECODE:'1'},encoding:'utf8'});assert.equal(result.status,0,result.stderr);
  assert.equal((await call(`${base}/${asid}/runs/${rid}/events`,alice)).status,410);const final=(await call(`${base}/${asid}/runs/${rid}`,alice)).json();assert.equal(final.content,content);assert.equal(final.journal_expired,true);
 });
 await t.test('logout revokes the cookie and authenticated endpoints',async()=>{
  assert.equal((await call('/api/auth/logout',alice,'POST')).status,204);assert.equal((await call('/api/auth/me',alice)).status,401);assert.equal((await call(base,alice)).status,401);
 });
 fs.writeFileSync('/private/tmp/finanzas-phase5-integration.json',JSON.stringify(metrics,null,2));
});

import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readEvents} from '../src/lib/run-stream';
const sid='s',rid='r';
function frame(id:number,type:string,data:Record<string,unknown>={}){return `id: ${id}\nevent: ${type}\ndata: ${JSON.stringify({type,event_id:id,run_id:rid,session_id:sid,...data})}\n\n`;}
test('deduplicates reconnect frames and snapshots replace accumulated text',async()=>{
 const original=globalThis.fetch;let text='A';let cursor=0;const seen:number[]=[];
 globalThis.fetch=async(_url,init)=>{assert.equal(new Headers(init?.headers).get('Last-Event-ID'),'0');return new Response(frame(0,'content',{delta:'A'})+frame(1,'content',{delta:'B'})+frame(2,'snapshot',{content:'FINAL'}),{headers:{'Content-Type':'text/event-stream'}});};
 try{await readEvents('/events',rid,sid,0,new AbortController().signal,e=>{seen.push(e.event_id);if(e.type==='content')text+=e.delta;if(e.type==='snapshot')text=e.content!;},n=>{cursor=n;});assert.equal(text,'FINAL');assert.deepEqual(seen,[1,2]);assert.equal(cursor,2);}finally{globalThis.fetch=original;}
});
test('rejects gaps and foreign execution identities without advancing cursor',async()=>{
 const original=globalThis.fetch;
 for(const data of [frame(2,'content',{delta:'lost'}),frame(0,'content',{delta:'private',run_id:'another'})]){
  globalThis.fetch=async()=>new Response(data,{headers:{'Content-Type':'text/event-stream'}});
  await assert.rejects(readEvents('/events',rid,sid,-1,new AbortController().signal,()=>assert.fail('must not emit'),()=>assert.fail('must not advance')));
 }
 globalThis.fetch=original;
});
for(const status of [410,429,503,507])test(`preserves ${status} for recovery UI`,async()=>{
 const original=globalThis.fetch;globalThis.fetch=async()=>new Response(null,{status,headers:{'Retry-After':'7'}});
 try{await assert.rejects(readEvents('/events',rid,sid,-1,new AbortController().signal,()=>{},()=>{}),(e:unknown)=>!!e&&typeof e==='object'&&'status'in e&&e.status===status);}finally{globalThis.fetch=original;}
});

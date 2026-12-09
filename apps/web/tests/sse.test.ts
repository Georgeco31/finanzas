import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SSEParser,type Frame} from '../src/lib/sse';
import {allowedPath,proxy} from '../src/lib/bff';
const wire='\ufeff: heartbeat\r\nid: 0\r\nevent: content\r\ndata: {"delta":"Hola 🌎"}\r\n\r\nid: 1\nevent: snapshot\ndata: first\ndata: second\n\n';
for(const width of [1,2,3,5,17,64,1000])test(`UTF-8/SSE fragmented in ${width}-byte chunks`,()=>{
 const result:Frame[]=[];const parser=new SSEParser(e=>result.push(e));const bytes=new TextEncoder().encode(wire);
 for(let i=0;i<bytes.length;i+=width)parser.feed(bytes.slice(i,i+width));parser.finish();assert.equal(result.length,2);assert.equal(JSON.parse(result[0].data).delta,'Hola 🌎');assert.equal(result[1].data,'first\nsecond');assert.equal(result[1].id,'1');
});
test('rejects incomplete UTF-8, partial frames and excessive size',()=>{
 assert.throws(()=>{const p=new SSEParser(()=>{});p.feed(new Uint8Array([0xf0,0x9f]));p.finish();});
 assert.throws(()=>{const p=new SSEParser(()=>{});p.feed(new TextEncoder().encode('data: incomplete'));p.finish();});
 assert.throws(()=>{new SSEParser(()=>{},4).feed(new TextEncoder().encode('data: too large'));});
});
test('proxy only permits public FastAPI contracts',()=>{
 for(const path of ['/agents/finanzas-ai/runs','/api/agents/other/conversations','/api/internal/contract','/api/auth/unknown','https://evil.test'])assert.equal(allowedPath(path),false);
 assert.equal(allowedPath('/api/auth/csrf'),true);assert.equal(allowedPath('/api/agents/finanzas-ai/conversations'),true);
});
test('proxy rejects hostile origins, cross-origin fetch and oversized JSON before contacting backend',async()=>{
 const url='https://localhost:3000/api/auth/login';
 for(const headers of ([{'Origin':'https://evil.test','Content-Type':'application/json'},{'Origin':'https://localhost:3000','Sec-Fetch-Site':'same-site','Content-Type':'application/json'}] as Record<string,string>[])){
  assert.equal((await proxy(new Request(url,{method:'POST',headers,body:'{}'}))).status,403);
 }
 assert.equal((await proxy(new Request(url,{method:'POST',headers:{Origin:'https://localhost:3000','Content-Type':'application/json'},body:'x'.repeat(4097)}))).status,413);
});

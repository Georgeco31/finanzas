/** Server-only transport to public FastAPI. No AgentOS route or credential is accepted. */
import https from 'node:https';
import fs from 'node:fs';
import path from 'node:path';
import {Readable} from 'node:stream';
const uuid='[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}';
const base='/api/agents/finanzas-ai';
const patterns=[new RegExp(`^${base}/conversations(?:/${uuid}(?:/runs(?:/${uuid}(?:/(?:events|recover|cancel))?)?)?)?$`),new RegExp(`^${base}/creation-operations/${uuid}(?:/reconcile)?$`)];
export function allowedPath(value:string){return /^\/api\/auth\/(csrf|register|login|logout|me)$/.test(value)||patterns.some(p=>p.test(value));}
export function origins(){
 if(process.env.FINANZAS_LOCAL_HTTP==='1')throw new Error('HTTPS required');
 const upstream=new URL(process.env.FINANZAS_BACKEND_ORIGIN||'https://localhost:8443');
 const publicUrl=new URL(process.env.FINANZAS_WEB_ORIGIN||'https://localhost:3000');
 for(const u of [upstream,publicUrl])if(u.protocol!=='https:'||u.hostname!=='localhost'||u.pathname!=='/'||u.search||u.hash||u.username||u.password)throw new Error('Invalid local transport configuration');
 if(upstream.origin===publicUrl.origin)throw new Error('Backend and web listeners must differ');
 return {upstream,publicUrl};
}
function cookieOnly(value:string|null){const name='__Host-finanzas_session';return value?.split(';').map(v=>v.trim()).find(v=>new RegExp(`^${name}=[A-Za-z0-9_-]{43}$`).test(v))||'';}
const unavailable=()=>Response.json({detail:'El servicio no está disponible. Inténtalo de nuevo.'},{status:503,headers:{'Cache-Control':'no-store'}});
export async function backend(pathname:string,headers:Headers,method='GET',body?:Uint8Array,signal?:AbortSignal):Promise<Response>{
 const {upstream}=origins();
 const ca=fs.readFileSync(process.env.FINANZAS_BACKEND_CA||path.resolve('../../.local-tls/ca.pem'));
 return new Promise(resolve=>{
  const outgoing:Record<string,string>={'Accept':'application/json','Accept-Encoding':'identity'};
  const cookie=cookieOnly(headers.get('cookie'));if(cookie)outgoing.Cookie=cookie;
  for(const name of ['x-csrf-token','idempotency-key','last-event-id']){const v=headers.get(name);if(v)outgoing[name]=v;}
  if(method!=='GET'){outgoing.Origin=upstream.origin;outgoing['Content-Type']='application/json';outgoing['Content-Length']=String(body?.length||0);}
  if(pathname.endsWith('/events')||pathname.includes('/events?'))outgoing.Accept='text/event-stream';
  let answered=false;
  const request=https.request(new URL(pathname,upstream),{method,headers:outgoing,ca,rejectUnauthorized:true,family:4},response=>{
   answered=true;clearTimeout(headerTimer);
   const resultHeaders=new Headers({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});
   for(const name of ['content-type','retry-after','idempotency-replayed','x-accel-buffering','vary']){
    const value=response.headers[name];if(typeof value==='string')resultHeaders.set(name,value);
   }
   for(const cookie of response.headers['set-cookie']||[])resultHeaders.append('Set-Cookie',cookie);
   const code=response.statusCode||503;
   const stream=Readable.toWeb(response) as ReadableStream<Uint8Array>;
   resolve(new Response(code===204?null:stream,{status:code,headers:resultHeaders}));
  });
  const headerTimer=setTimeout(()=>request.destroy(),15000);headerTimer.unref();
  request.setTimeout(150000,()=>request.destroy());
  request.on('error',()=>{clearTimeout(headerTimer);if(!answered)resolve(unavailable());});
  signal?.addEventListener('abort',()=>request.destroy(),{once:true});
  if(signal?.aborted)request.destroy();
  request.end(body);
 });
}
export async function proxy(request:Request):Promise<Response>{
 const url=new URL(request.url);
 if(!allowedPath(url.pathname))return new Response(null,{status:404});
 if(!['GET','POST','PATCH','DELETE'].includes(request.method))return new Response(null,{status:405});
 const {publicUrl}=origins();
 const supplied=request.headers.get('origin');const site=request.headers.get('sec-fetch-site');
 if((supplied&&supplied!==publicUrl.origin)||(site&& !['same-origin','none'].includes(site))||(request.method!=='GET'&&supplied!==publicUrl.origin))return Response.json({detail:'Origen no permitido'},{status:403});
 let body:Uint8Array|undefined;
 if(request.method!=='GET'){
  if(request.headers.get('content-type')?.split(';')[0]!=='application/json')return new Response(null,{status:415});
  const reader=request.body?.getReader();const chunks:Uint8Array[]=[];let size=0;
  if(reader)while(true){const part=await reader.read();if(part.done)break;size+=part.value.length;if(size>4096){await reader.cancel();return new Response(null,{status:413});}chunks.push(part.value);}
  body=new Uint8Array(size);let offset=0;for(const c of chunks){body.set(c,offset);offset+=c.length;}
 }
 try{return await backend(url.pathname+url.search,request.headers,request.method,body,request.signal);}catch{return unavailable();}
}

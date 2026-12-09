import {ApiError} from './api';
import {SSEParser} from './sse';
import type {PublicEvent} from './types';
const kinds=new Set(['status','content','tool','snapshot','completed','failed','cancelled','error']);
/** A cursor advances only after a validated event has reached the state controller. */
export async function readEvents(url:string,rid:string,sid:string,after:number,signal:AbortSignal,onEvent:(e:PublicEvent)=>void,onCursor:(n:number)=>void){
 const response=await fetch(url,{credentials:'same-origin',cache:'no-store',signal,headers:{Accept:'text/event-stream',...(after>=0?{'Last-Event-ID':String(after)}:{})}});
 if(!response.ok)throw new ApiError(response.status,Number(response.headers.get('retry-after'))||0);
 if(!response.body||!response.headers.get('content-type')?.startsWith('text/event-stream'))throw new Error('Invalid SSE response');
 const reader=response.body.getReader();let cursor=after;
 const parser=new SSEParser(frame=>{
  const data=JSON.parse(frame.data) as PublicEvent;
  if(!/^\d+$/.test(frame.id)||Number(frame.id)!==data.event_id||!Number.isSafeInteger(data.event_id)||data.event_id>2047||data.run_id!==rid||data.session_id!==sid||data.type!==frame.event||!kinds.has(data.type))throw new Error('Invalid SSE identity');
  if(data.event_id<=cursor)return;
  if(data.event_id!==cursor+1)throw new Error('Public journal gap');
  if(data.type==='content'&&typeof data.delta!=='string')throw new Error('Invalid content');
  if(data.type==='snapshot'&&typeof data.content!=='string')throw new Error('Invalid snapshot');
  onEvent(data);cursor=data.event_id;onCursor(cursor);
 });
 try{while(true){const part=await reader.read();if(part.done)break;parser.feed(part.value);}parser.finish();}
 finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
 return cursor;
}

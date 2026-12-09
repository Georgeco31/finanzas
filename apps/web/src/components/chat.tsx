'use client';
import {useCallback,useDeferredValue,useEffect,useLayoutEffect,useRef,useState,memo,type FormEvent} from 'react';
import {useRouter} from 'next/navigation';
import * as Dialog from '@radix-ui/react-dialog';
import {ArrowDown,ArrowUp,ArrowUpRight,Check,CircleAlert,LoaderCircle,LogOut,Menu,PanelLeftClose,PanelLeftOpen,Pencil,RefreshCw,Search,Square,SquarePen,Trash2,X} from 'lucide-react';
import {api,ApiError,clearCsrf} from '@/lib/api';
import {tabStore} from '@/lib/tab-store';
import {readEvents} from '@/lib/run-stream';
import {CONVERSATIONS,terminal,type Conversation,type Message,type PublicEvent,type Run,type User} from '@/lib/types';
import {Brand} from './brand';
import {Markdown,CopyButton} from './markdown';

type Ticket={sid:string;rid?:string;key:string;message:string};
type Creation={key:string;name:string};
const runUrl=(sid:string,rid:string)=>`${CONVERSATIONS}/${sid}/runs/${rid}`;
const labels:Record<string,string>={pending:'Preparando la respuesta',active:'Analizando tu consulta',uncertain:'La ejecución necesita recuperación',unrecoverable:'No se pudo recuperar la ejecución',cancelling:'Cancelación solicitada',cancelled:'Cancelación confirmada',completed:'Respuesta completada',failed:'La respuesta no pudo completarse',paused:'La ejecución requiere atención'};
const activities:Record<string,string>={knowledge:'Consultando documentos',search:'Buscando información',calculation:'Realizando cálculos',tool:'Utilizando una herramienta'};
const suggestions=[['Ordenar mis finanzas','¿Cómo puedo organizar mis ingresos, gastos y ahorro mensual?'],['Comparar alternativas','¿Qué debería considerar al comparar dos alternativas de inversión?'],['Entender un cálculo','Ayúdame a entender cómo se calcula el interés compuesto.']];
const MessageCard=memo(function MessageCard({message}:{message:Message}){return message.role==='user'?<article className="user-message" aria-label="Tu mensaje"><p>{message.content}</p><CopyButton text={message.content}/></article>:<article className="assistant-message" aria-label="Respuesta de Finanzas AI"><div className="message-author"><Brand compact/><span>Finanzas AI</span></div><Markdown content={message.content}/><CopyButton text={message.content} label="Copiar respuesta"/></article>;});
function RunBody({run}:{run:Run}){const deferred=useDeferredValue(run.content);return <Markdown content={terminal(run.state)?run.content:deferred}/>;}

export function Chat({user}:{user:User}){
 const router=useRouter();const storeKey=`finanzas-runs:${user.id}`;const createKey=`finanzas-create:${user.id}`;
 const [conversations,setConversations]=useState<Conversation[]>([]);const [more,setMore]=useState(false);const [loadingList,setLoadingList]=useState(true);const [query,setQuery]=useState('');
 const [selected,setSelected]=useState<Conversation|null>(null);const [messages,setMessages]=useState<Message[]>([]);const [draft,setDraft]=useState('');const [loading,setLoading]=useState(false);const [sending,setSending]=useState(false);
 const [run,setRun]=useState<Run|null>(null);const [activity,setActivity]=useState('');const [notice,setNotice]=useState('');const [announcement,setAnnouncement]=useState('');const [unknown,setUnknown]=useState<Ticket|null>(null);const [creation,setCreation]=useState<Creation|null>(null);
 const [collapsed,setCollapsed]=useState(false);const [mobile,setMobile]=useState(false);const [edit,setEdit]=useState<'rename'|'delete'|null>(null);const [name,setName]=useState('');const [editing,setEditing]=useState(false);const [jump,setJump]=useState(false);
 const [logoutBusy,setLogoutBusy]=useState(false);
 const selectedRef=useRef<string|null>(null);const generation=useRef(0);const streamAbort=useRef<AbortController|null>(null);const tickets=useRef<Record<string,Ticket>>({});const creationRef=useRef<Creation|null>(null);
 const transcript=useRef<HTMLDivElement>(null);const composer=useRef<HTMLTextAreaElement>(null);const sticky=useRef(true);const submitting=useRef(false);const loggedOut=useRef(false);const pendingFrame=useRef<number|null>(null);
 const detach=useCallback(()=>{generation.current++;streamAbort.current?.abort();streamAbort.current=null;if(pendingFrame.current!==null){cancelAnimationFrame(pendingFrame.current);pendingFrame.current=null;}},[]);
 const isBusy=!!run&&!terminal(run.state);const status=run?labels[run.state]:'';
 function persist(){if(loggedOut.current)return;try{tabStore.set(storeKey,JSON.stringify(tickets.current));}catch{/* Storage may be disabled; server idempotency remains authoritative. */}}
 const handleError=useCallback((e:unknown)=>{
  if(e instanceof ApiError&&e.status===401){loggedOut.current=true;detach();clearCsrf();tabStore.remove(storeKey);tabStore.remove(createKey);router.replace('/login?expired=1');router.refresh();return;}
  setNotice(e instanceof ApiError?e.message+(e.retryAfter?` Espera ${e.retryAfter} segundos.`:''):'Se perdió la conexión. Puedes recuperar el estado sin volver a enviar el mensaje.');
 },[router,storeKey,createKey,detach]);
 const list=useCallback(async(offset=0)=>{
  try{const result=await api<{conversations:Conversation[]}>(`${CONVERSATIONS}?limit=50&offset=${offset}`);setConversations(old=>offset?[...old,...result.conversations.filter(c=>!old.some(x=>x.session_id===c.session_id))]:result.conversations);setMore(result.conversations.length===50);}
  catch(e){handleError(e);}finally{setLoadingList(false);}
 },[handleError]);
 useEffect(()=>{
  try{const saved=JSON.parse(tabStore.get(storeKey)||'{}');if(saved&&typeof saved==='object')for(const [sid,ticket] of Object.entries(saved)){const t=ticket as Ticket;if(t.sid===sid&&typeof t.key==='string'&&typeof t.message==='string'&&(!t.rid||typeof t.rid==='string'))tickets.current[sid]=t;}
   const c=JSON.parse(tabStore.get(createKey)||'null');if(c&&typeof c.key==='string'&&typeof c.name==='string'){creationRef.current=c;setCreation(c);}}
  catch{tabStore.remove(storeKey);tabStore.remove(createKey);}
  void list();
  return ()=>{streamAbort.current?.abort();if(pendingFrame.current!==null)cancelAnimationFrame(pendingFrame.current);};
 },[list,storeKey,createKey]);
 useLayoutEffect(()=>{if(sticky.current&&transcript.current)transcript.current.scrollTop=transcript.current.scrollHeight;},[messages,run?.content,activity]);
 useLayoutEffect(()=>{if(composer.current){composer.current.style.height='auto';composer.current.style.height=Math.min(composer.current.scrollHeight,200)+'px';}},[draft]);

 function remember(ticket:Ticket){if(loggedOut.current)return;tickets.current[ticket.sid]=ticket;persist();}
 function forget(sid:string){delete tickets.current[sid];persist();}
 async function follow(ticket:Ticket){
  if(!ticket.rid||loggedOut.current)return;
  detach();const version=generation.current;const abort=new AbortController();streamAbort.current=abort;const rid=ticket.rid;const sid=ticket.sid;let cursor=-1;let content='';let view:Run;let historicalTerminal=false;
  const valid=()=>!abort.signal.aborted&&generation.current===version&&selectedRef.current===sid;
  try{view=await api<Run>(runUrl(sid,rid),{signal:abort.signal});if(!valid())return;historicalTerminal=terminal(view.state);setRun(historicalTerminal?view:{...view,content:''});}
  catch(e){if(valid())handleError(e);return;}
  const flush=()=>{if(valid())setRun({...view,content});pendingFrame.current=null;};
  const publish=()=>{if(historicalTerminal)return;if(pendingFrame.current===null)pendingFrame.current=requestAnimationFrame(flush);};
  const event=(e:PublicEvent)=>{
   if(!valid())return;
   if(e.type==='content')content+=e.delta!;
   if(e.type==='snapshot'){content=e.content!;if(e.events_complete!==undefined)view.events_complete=e.events_complete;}
   if(e.type==='tool'){setActivity(`${activities[e.activity||'']||activities.tool}${e.state==='completed'?' · completado':e.state==='failed'?' · no se pudo completar':''}`);}
   if(e.type==='status'&&e.state&&e.state in labels){view.state=e.state as Run['state'];setAnnouncement(labels[e.state]);}
   if(['completed','cancelled','failed'].includes(e.type)){view.state=e.type as Run['state'];setAnnouncement(labels[e.type]);setActivity('');}
   if(e.type==='error')setNotice(e.code==='native_event_gap'?'Se detectaron eventos faltantes. Recupera la respuesta para comprobar el resultado.':'La conexión se interrumpió. El mensaje no se enviará de nuevo.');
   publish();
  };
  for(let attempt=0;attempt<4&&valid();attempt++){
   try{
    await readEvents(runUrl(sid,rid)+'/events',rid,sid,cursor,abort.signal,event,n=>{cursor=n;});
    if(!valid())return;
    const result=await api<Run>(runUrl(sid,rid),{signal:abort.signal});view=result;
    if(terminal(result.state)){
     content=result.content;flush();setAnnouncement(labels[result.state]);setActivity('');forget(sid);if(result.state==='cancelled')setNotice('El servicio confirmó la cancelación. Una operación externa puede tardar en detenerse.');
     if(!result.events_complete)setNotice('Se recuperó el resultado guardado. Algunos eventos intermedios no están disponibles.');
     const saved=await api<Conversation>(`${CONVERSATIONS}/${sid}`,{signal:abort.signal});if(valid()){setMessages(saved.messages.filter(m=>m.role==='user'||m.role==='assistant'));setSelected(saved);void list();}return;
    }
    flush();
    if(['uncertain','unrecoverable','paused','cancelling'].includes(result.state))return;
   }catch(e){
    if(!valid())return;
    if(e instanceof ApiError&&e.status===410){
     try{const final=await api<Run>(runUrl(sid,rid),{signal:abort.signal});if(!valid())return;setRun(final);setActivity('');setNotice('El registro de eventos expiró. Se muestra el resultado guardado.');setAnnouncement(labels[final.state]);if(terminal(final.state))forget(sid);return;}catch(failure){handleError(failure);return;}
    }
    if(e instanceof ApiError&&e.status===401){handleError(e);return;}
    if(e instanceof ApiError&&[403,404,429,507].includes(e.status)){handleError(e);return;}
    if(attempt===3){handleError(e);setRun(old=>old?{...old,state:'uncertain'}:old);return;}
   }
   if(valid()){setActivity('Reconectando con la respuesta');await new Promise(resolve=>setTimeout(resolve,Math.min(500*2**attempt,2000)));}
  }
 }
 async function open(c:Conversation){
  if(submitting.current)return;detach();const version=generation.current;selectedRef.current=c.session_id;setSelected(c);setMessages([]);setRun(null);setUnknown(null);setNotice('');setActivity('');setLoading(true);setMobile(false);sticky.current=true;setJump(false);
  try{const detail=await api<Conversation>(`${CONVERSATIONS}/${c.session_id}`);if(generation.current!==version)return;setSelected(detail);setMessages(detail.messages.filter(m=>m.role==='user'||m.role==='assistant'));
   const ticket=tickets.current[c.session_id];if(ticket?.rid)void follow(ticket);else if(ticket){setUnknown(ticket);setDraft(ticket.message);}}
  catch(e){if(generation.current===version)handleError(e);}finally{if(selectedRef.current===c.session_id)setLoading(false);}
 }
 async function ensureConversation(){
  if(selectedRef.current){const item=conversations.find(c=>c.session_id===selectedRef.current)||selected;if(item)return item;}
  const operation=creationRef.current||{key:crypto.randomUUID(),name:'Nueva conversación'};creationRef.current=operation;setCreation(operation);tabStore.set(createKey,JSON.stringify(operation));
  const c=await api<Conversation>(CONVERSATIONS,{method:'POST',body:{name:operation.name},key:operation.key});
  creationRef.current=null;setCreation(null);tabStore.remove(createKey);setConversations(old=>[c,...old.filter(x=>x.session_id!==c.session_id)]);selectedRef.current=c.session_id;setSelected(c);setMessages(c.messages);return c;
 }
 async function newConversation(){if(submitting.current)return;detach();selectedRef.current=null;setSelected(null);setMessages([]);setRun(null);setUnknown(null);setDraft('');setNotice('');setActivity('');setMobile(false);sticky.current=true;setJump(false);composer.current?.focus();}
 async function send(event?:FormEvent,ticketOverride?:Ticket){
  event?.preventDefault();const text=ticketOverride?.message||draft.trim();if(!text||submitting.current||(!ticketOverride&&isBusy))return;
  if(text.length>3000||new TextEncoder().encode(JSON.stringify({message:text})).length>4096){setNotice('Acorta el mensaje: admite hasta 3.000 caracteres y 4 KB.');return;}
  submitting.current=true;setSending(true);setNotice('');let ticket=ticketOverride;
  try{
   const c=await ensureConversation();ticket=ticket||{sid:c.session_id,key:crypto.randomUUID(),message:text};remember(ticket);setUnknown(null);setDraft('');sticky.current=true;setJump(false);
   setMessages(old=>ticketOverride?old:[...old,{role:'user',content:text}]);
   const value=await api<Run>(`${CONVERSATIONS}/${c.session_id}/runs`,{method:'POST',body:{message:ticket.message},key:ticket.key});ticket={...ticket,rid:value.run_id};remember(ticket);setRun(value);void follow(ticket);
  }catch(e){
   if(ticket){if(!(e instanceof ApiError)||e.status===503){setUnknown(ticket);setNotice('No pudimos confirmar el envío. Puedes comprobarlo usando la misma clave; no se reenviará automáticamente.');}else{forget(ticket.sid);setDraft(ticket.message);try{const c=await api<Conversation>(`${CONVERSATIONS}/${ticket.sid}`);setMessages(c.messages);}catch{}handleError(e);}}
   else{setDraft(text);handleError(e);}
  }finally{submitting.current=false;setSending(false);}
 }
 async function recoverCreation(){const c=creationRef.current;if(!c)return;setSending(true);try{const result=await api<{state:string;session_id:string;manual_review:boolean}>(`/api/agents/finanzas-ai/creation-operations/${c.key}/reconcile`,{method:'POST'});if(result.state==='active'){const detail=await api<Conversation>(`${CONVERSATIONS}/${result.session_id}`);creationRef.current=null;setCreation(null);tabStore.remove(createKey);await list();await open(detail);}else setNotice(result.manual_review?'La conversación requiere conciliación del servicio. No se creará otra automáticamente.':'La conversación sigue pendiente. Comprueba su estado más tarde.');}catch(e){handleError(e);}finally{setSending(false);}}
 async function recover(preserveNotice=false){if(!run)return;if(!preserveNotice)setNotice('');try{await api(runUrl(run.session_id,run.run_id)+'/recover',{method:'POST'});const ticket=tickets.current[run.session_id]||{sid:run.session_id,rid:run.run_id,key:'',message:''};void follow(ticket);}catch(e){handleError(e);}}
 async function cancel(){if(!run)return;try{const result=await api<Run>(runUrl(run.session_id,run.run_id)+'/cancel',{method:'POST'});setRun(old=>old?{...old,state:result.state}:result);setAnnouncement(labels[result.state]);if(result.state==='cancelling')setNotice('Se solicitó la cancelación. Esperamos la confirmación del servicio.');if(result.state==='cancelled')setNotice('El servicio confirmó la cancelación. Una operación externa puede tardar en detenerse.');void recover(true);}catch(e){handleError(e);}}
 async function mutate(){if(!selected||editing)return;setEditing(true);try{if(edit==='rename'){const updated=await api<Conversation>(`${CONVERSATIONS}/${selected.session_id}`,{method:'PATCH',body:{name:name.trim()}});setSelected(updated);setConversations(old=>old.map(c=>c.session_id===updated.session_id?updated:c));}else{await api(`${CONVERSATIONS}/${selected.session_id}`,{method:'DELETE'});forget(selected.session_id);setConversations(old=>old.filter(c=>c.session_id!==selected.session_id));await newConversation();}setEdit(null);setAnnouncement(edit==='rename'?'Nombre actualizado':'Conversación eliminada del historial');}catch(e){handleError(e);setEdit(null);}finally{setEditing(false);}}
 async function logout(){if(logoutBusy)return;setLogoutBusy(true);try{await api('/api/auth/logout',{method:'POST'});loggedOut.current=true;detach();tabStore.remove(storeKey);tabStore.remove(createKey);clearCsrf();router.replace('/login');router.refresh();}catch(e){handleError(e);}finally{setLogoutBusy(false);}}
 const filtered=conversations.filter(c=>c.name.toLocaleLowerCase('es').includes(query.toLocaleLowerCase('es')));
 const showRun=run&&(!terminal(run.state)||messages.at(-1)?.role!=='assistant'||messages.at(-1)?.content!==run.content);
 function navigation(isMobile=false){return <><div className="sidebar-top"><Brand/><button className="icon-button" aria-label={isMobile?'Cerrar historial':'Contraer historial'} onClick={()=>isMobile?setMobile(false):setCollapsed(true)}>{isMobile?<X size={18}/>:<PanelLeftClose size={18}/>}</button></div><button className="new-conversation" onClick={()=>void newConversation()} disabled={sending}><SquarePen size={18}/>Nueva conversación</button><label className="history-search"><Search size={16}/><span className="sr-only">Buscar conversaciones cargadas</span><input type="search" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Buscar conversaciones"/></label><div className="history-label">Tus conversaciones</div><nav className="history-list" aria-label="Historial de conversaciones">{loadingList?<p className="sidebar-hint">Cargando historial…</p>:filtered.length?filtered.map(c=><button key={c.session_id} className={`history-item ${selected?.session_id===c.session_id?'selected':''}`} aria-current={selected?.session_id===c.session_id?'page':undefined} onClick={()=>void open(c)} title={c.name} aria-label={`Abrir conversación: ${c.name}`}>{c.name}</button>):<p className="sidebar-hint">{query?'No hay coincidencias en el historial cargado.':'Aquí encontrarás tus conversaciones.'}</p>}{more&&<button className="load-more" onClick={()=>void list(conversations.length)}>Cargar más conversaciones</button>}</nav><div className="account"><div className="account-avatar" aria-hidden="true">{user.email[0].toUpperCase()}</div><div className="account-details"><span>Tu espacio</span><span title={user.email}>{user.email}</span></div><button className="icon-button" onClick={()=>void logout()} disabled={logoutBusy} aria-label="Cerrar sesión"><LogOut size={17}/></button></div></>;}
 return <div className={`chat-app ${collapsed?'sidebar-collapsed':''}`}><a className="skip-link" href="#composer">Ir al mensaje</a><aside className="sidebar" aria-label="Navegación">{collapsed?<div className="sidebar-rail"><Brand compact/><button className="icon-button" aria-label="Expandir historial" onClick={()=>setCollapsed(false)}><PanelLeftOpen size={19}/></button><button className="icon-button" aria-label="Nueva conversación" onClick={()=>void newConversation()}><SquarePen size={19}/></button><button className="icon-button rail-logout" aria-label="Cerrar sesión" onClick={()=>void logout()} disabled={logoutBusy}><LogOut size={18}/></button></div>:navigation()}</aside><main className="chat-main"><header className="chat-header"><div className="header-title"><Dialog.Root open={mobile} onOpenChange={setMobile}><Dialog.Trigger asChild><button className="icon-button mobile-menu" aria-label="Abrir historial"><Menu size={20}/></button></Dialog.Trigger><Dialog.Portal><Dialog.Overlay className="dialog-overlay"/><Dialog.Content className="sidebar-dialog"><Dialog.Title className="sr-only">Historial de Finanzas AI</Dialog.Title><Dialog.Description className="sr-only">Abre una conversación o inicia una nueva consulta.</Dialog.Description>{navigation(true)}</Dialog.Content></Dialog.Portal></Dialog.Root><h1>{selected?.name||'Nueva consulta'}</h1></div>{selected&&<div className="conversation-actions"><button className="icon-button" aria-label="Renombrar conversación" disabled={isBusy} onClick={()=>{setName(selected.name);setEdit('rename');}}><Pencil size={16}/></button><button className="icon-button" aria-label="Eliminar conversación" disabled={isBusy} onClick={()=>setEdit('delete')}><Trash2 size={16}/></button></div>}</header><div className="thread" ref={transcript} onScroll={()=>{const el=transcript.current;if(el){sticky.current=el.scrollHeight-el.scrollTop-el.clientHeight<96;setJump(!sticky.current);}}}><div className="thread-column">{loading?<div className="thread-loading" role="status"><LoaderCircle className="spin" size={18}/>Abriendo conversación…</div>:!messages.length&&!run?<section className="welcome"><div className="welcome-brand"><Brand compact/></div><h2>Tus finanzas, con más claridad.</h2><p>Explora una idea, contrasta un cálculo<br className="desktop-break"/> o despeja una duda.</p><div className="suggestions">{suggestions.map(([label,prompt])=><button key={label} onClick={()=>{setDraft(prompt);composer.current?.focus();}}>{label}<ArrowUpRight size={16}/></button>)}</div></section>:<div className="message-list" role="region" aria-label="Mensajes de la conversación" aria-live="off">{messages.map((m,i)=><MessageCard key={`${i}-${m.role}`} message={m}/>)}{showRun&&<article className="assistant-message" aria-label="Respuesta de Finanzas AI"><div className="message-author"><Brand compact/><span>Finanzas AI</span></div>{run.content?<RunBody run={run}/>:<p className="waiting">La respuesta aparecerá aquí.</p>}{run.content&&<CopyButton text={run.content} label="Copiar respuesta"/>}</article>}</div>}{run&&<div className="run-state" data-state={run.state}>{run.state==='completed'?<Check size={14}/>:run.state==='failed'?<CircleAlert size={14}/>:run.state==='cancelled'?<Square size={14}/>:<LoaderCircle className={['active','pending'].includes(run.state)?'spin':''} size={14}/>}<span>{activity||status}</span>{!terminal(run.state)&&<button className="text-button" onClick={()=>void recover()}><RefreshCw size={14}/>Recuperar respuesta</button>}</div>}</div></div>{jump&&<button className="jump-latest" onClick={()=>{sticky.current=true;setJump(false);transcript.current?.scrollTo({top:transcript.current.scrollHeight,behavior:'auto'});}} aria-label="Ir al último mensaje"><ArrowDown size={17}/>Último mensaje</button>}<div className="composer-area"><div className="composer-column">{notice&&<div className="notice" role="alert"><p>{notice}</p><button className="icon-button" onClick={()=>setNotice('')} aria-label="Cerrar aviso"><X size={16}/></button></div>}{unknown&&<div className="recovery-notice"><span>El envío no está confirmado.</span><button className="text-button" onClick={()=>void send(undefined,unknown)} disabled={sending}>Comprobar envío</button></div>}{creation&&<div className="recovery-notice"><span>Hay una creación pendiente.</span><button className="text-button" onClick={()=>void recoverCreation()} disabled={sending}>Comprobar conversación</button></div>}<form className="composer" onSubmit={e=>void send(e)}><label htmlFor="composer" className="sr-only">Mensaje para Finanzas AI</label><textarea ref={composer} id="composer" value={draft} onChange={e=>setDraft(e.target.value)} placeholder="¿Qué te gustaría entender de tus finanzas?" rows={2} maxLength={3000} disabled={sending||isBusy||!!unknown} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send();}}}/><div className="composer-bottom"><span>{isBusy?'La ejecución continúa en el servicio.':'Enter para enviar · Shift + Enter para otra línea'}</span>{isBusy?<button type="button" className="send-button stop-button" onClick={()=>void cancel()} aria-label="Solicitar cancelación" disabled={run?.state==='cancelling'}><Square size={15} fill="currentColor"/></button>:<button className="send-button" aria-label="Enviar mensaje" disabled={!draft.trim()||sending||!!unknown}>{sending?<LoaderCircle className="spin" size={18}/>:<ArrowUp size={20}/>}</button>}</div></form><p className="composer-disclaimer">Finanzas AI puede cometer errores. Verifica la información antes de decidir.</p></div></div><div className="sr-only" role="status" aria-live="polite" aria-atomic="true">{announcement}</div></main><Dialog.Root open={edit!==null} onOpenChange={value=>{if(!value&&!editing)setEdit(null);}}><Dialog.Portal><Dialog.Overlay className="dialog-overlay"/><Dialog.Content className="edit-dialog"><Dialog.Title>{edit==='rename'?'Renombrar conversación':'Eliminar conversación'}</Dialog.Title><Dialog.Description>{edit==='rename'?'Elige un nombre para encontrarla fácilmente.':'Dejará de estar disponible en tu historial. No podrás restaurarla desde esta aplicación.'}</Dialog.Description>{edit==='rename'&&<><label htmlFor="conversation-name">Nombre</label><input id="conversation-name" value={name} onChange={e=>setName(e.target.value)} maxLength={120} onKeyDown={e=>{if(e.key==='Enter'&&name.trim())void mutate();}}/></>}<div className="dialog-actions"><button className="secondary" onClick={()=>setEdit(null)} disabled={editing}>Cancelar</button><button className="primary" onClick={()=>void mutate()} disabled={editing||(edit==='rename'&&!name.trim())}>{editing?'Guardando…':edit==='rename'?'Guardar nombre':'Eliminar conversación'}</button></div></Dialog.Content></Dialog.Portal></Dialog.Root></div>;
}

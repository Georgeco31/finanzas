/** Cookies are transported by the browser; JavaScript never reads the HttpOnly session. */
let csrfToken:string|null=null;
export class ApiError extends Error{constructor(public status:number,public retryAfter:number=0){super(errorText(status));}}
export function errorText(status:number){return ({401:'Tu sesión ha expirado. Inicia sesión para continuar.',403:'No se pudo validar la solicitud. Actualiza la página e inténtalo de nuevo.',404:'La conversación no está disponible.',409:'La operación está pendiente o la conversación tiene una ejecución sin resolver.',410:'El registro de eventos expiró. Puedes recuperar el resultado guardado.',413:'El mensaje es demasiado largo.',422:'Revisa los datos introducidos.',429:'Has alcanzado el límite de solicitudes. Espera antes de continuar.',503:'El servicio no está disponible. Puedes consultar el estado o intentarlo más tarde.',507:'No hay capacidad para una nueva ejecución. El contenido guardado se conserva.'} as Record<number,string>)[status]||'No se pudo completar la operación. Inténtalo de nuevo.';}
export async function csrf(){
 const response=await fetch('/api/auth/csrf',{credentials:'same-origin',cache:'no-store'});
 if(!response.ok)throw new ApiError(response.status);
 csrfToken=(await response.json()).csrf_token;return csrfToken!;
}
export function clearCsrf(){csrfToken=null;}
export async function api<T>(path:string,options:{method?:string;body?:unknown;key?:string;signal?:AbortSignal}={}):Promise<T>{
 const method=options.method||'GET';const headers:Record<string,string>={};
 if(method!=='GET'){headers['Content-Type']='application/json';headers['X-CSRF-Token']=csrfToken||await csrf();if(options.key)headers['Idempotency-Key']=options.key;}
 const response=await fetch(path,{method,credentials:'same-origin',cache:'no-store',headers,body:method==='GET'?undefined:JSON.stringify(options.body||{}),signal:options.signal});
 if(!response.ok){if(response.status===401||response.status===403)clearCsrf();throw new ApiError(response.status,Number(response.headers.get('retry-after'))||0);}
 if(response.status===204)return undefined as T;
 const data=await response.json();if(data.csrf_token)csrfToken=data.csrf_token;return data as T;
}

'use client';
import {useState,type FormEvent} from 'react';
import Link from 'next/link';
import {useRouter} from 'next/navigation';
import {ArrowRight,Eye,EyeOff,LoaderCircle} from 'lucide-react';
import {api,ApiError} from '@/lib/api';
import {Brand} from './brand';
export function AuthForm({mode,expired=false}:{mode:'login'|'register';expired?:boolean}){
 const router=useRouter();const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [visible,setVisible]=useState(false);const register=mode==='register';
 async function submit(event:FormEvent<HTMLFormElement>){
  event.preventDefault();if(busy)return;setError('');setBusy(true);const data=new FormData(event.currentTarget);
  try{await api('/api/auth/'+mode,{method:'POST',body:{email:String(data.get('email')),password:String(data.get('password'))}});router.replace('/');router.refresh();}
  catch(e){setError(e instanceof ApiError?(e.status===401?'El correo o la contraseña no son correctos.':e.status===409?'No se pudo completar el registro con este correo.':e.message):'No se pudo conectar con el servicio. Inténtalo de nuevo.');}
  finally{setBusy(false);}
 }
 return <main className="auth-page"><Link href="/login" className="auth-brand" aria-label="Finanzas AI, inicio"><Brand/></Link><section className="auth-panel" aria-labelledby="auth-title"><div className="auth-heading"><h1 id="auth-title">{register?'Tu próximo paso financiero.':'Retoma la conversación.'}</h1><p>{register?'Un espacio para entender tus finanzas, a tu ritmo.':'Entra a tu espacio de análisis financiero.'}</p></div>{expired&&<p className="form-error" role="status">Tu sesión ha expirado. Inicia sesión para continuar.</p>}<form onSubmit={submit} aria-busy={busy}><label htmlFor="email">Correo electrónico</label><input id="email" name="email" type="email" autoComplete="email" placeholder="nombre@correo.com" required maxLength={254} disabled={busy}/><label htmlFor="password">Contraseña</label><div className="password-field"><input id="password" name="password" type={visible?'text':'password'} autoComplete={register?'new-password':'current-password'} required minLength={register?12:1} maxLength={128} disabled={busy} aria-describedby={register?'password-hint':undefined}/><button className="icon-button" type="button" onClick={()=>setVisible(!visible)} aria-label={visible?'Ocultar contraseña':'Mostrar contraseña'}>{visible?<EyeOff size={18}/>:<Eye size={18}/>}</button></div>{register&&<p className="field-hint" id="password-hint">Entre 12 y 128 caracteres. Puedes usar una frase.</p>}{error&&<p className="form-error" role="alert">{error}</p>}<button className="primary auth-submit" disabled={busy}>{busy?<LoaderCircle className="spin" size={18}/>:<>{register?'Crear cuenta':'Entrar'}<ArrowRight size={18}/></>}</button></form><p className="auth-switch">{register?'¿Ya tienes una cuenta?':'¿Primera vez aquí?'} <Link href={register?'/login':'/register'}>{register?'Iniciar sesión':'Crear una cuenta'}</Link></p></section><p className="auth-footer">Claridad para decidir. Espacio para pensar.</p></main>;
}

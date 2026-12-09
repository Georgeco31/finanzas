import {headers} from 'next/headers';
import {backend} from './bff';
import type {User} from './types';
export async function currentUser():Promise<{user:User|null;unavailable:boolean}>{
 try{
  const h=new Headers();h.set('cookie',(await headers()).get('cookie')||'');
  const response=await backend('/api/auth/me',h);
  if(response.status===401)return {user:null,unavailable:false};
  if(!response.ok)return {user:null,unavailable:true};
  return {user:(await response.json()).user,unavailable:false};
 }catch{return {user:null,unavailable:true};}
}

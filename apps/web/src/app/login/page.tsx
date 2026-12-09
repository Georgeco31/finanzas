import {redirect} from 'next/navigation';
import {currentUser} from '@/lib/session';
import {AuthForm} from '@/components/auth-form';
export const dynamic='force-dynamic';
export default async function Login({searchParams}:{searchParams:Promise<{expired?:string}>}){const {user}=await currentUser();if(user)redirect('/');return <AuthForm mode="login" expired={(await searchParams).expired==='1'}/>;}

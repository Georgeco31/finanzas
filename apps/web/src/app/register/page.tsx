import {redirect} from 'next/navigation';
import {currentUser} from '@/lib/session';
import {AuthForm} from '@/components/auth-form';
export const dynamic='force-dynamic';
export default async function Register(){const {user}=await currentUser();if(user)redirect('/');return <AuthForm mode="register"/>;}

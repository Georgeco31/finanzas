import {redirect} from 'next/navigation';
import {currentUser} from '@/lib/session';
import {Chat} from '@/components/chat';
export const dynamic='force-dynamic';
export default async function Home(){const {user,unavailable}=await currentUser();if(unavailable)return <main className="service-page"><h1>Tu espacio no está disponible.</h1><p>No se pudo conectar con el servicio. Tus conversaciones guardadas se conservan.</p><form action="/"><button className="secondary">Volver a intentar</button></form></main>;if(!user)redirect('/login');return <Chat user={user}/>;}

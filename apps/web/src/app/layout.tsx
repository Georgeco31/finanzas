import type {Metadata} from 'next';
import './globals.css';
import 'katex/dist/katex.min.css';
export const metadata:Metadata={title:'Finanzas AI · Tu espacio financiero',description:'Conversaciones privadas para comprender tus finanzas.'};
export default function RootLayout({children}:{children:React.ReactNode}){return <html lang="es"><body>{children}</body></html>;}

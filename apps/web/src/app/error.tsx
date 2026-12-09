'use client';
export default function ErrorPage({reset}:{reset:()=>void}){return <main className="service-page"><h1>No pudimos abrir tu espacio.</h1><p>El contenido guardado se conserva. Inténtalo de nuevo.</p><button className="primary" onClick={reset}>Volver a intentar</button></main>;}

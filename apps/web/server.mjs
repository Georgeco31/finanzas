import next from 'next';
import https from 'node:https';
import fs from 'node:fs';
import path from 'node:path';
if(process.env.FINANZAS_LOCAL_HTTP==='1')throw new Error('HTTP mode was removed; use HTTPS localhost');
const origin=new URL(process.env.FINANZAS_WEB_ORIGIN || 'https://localhost:3000');
if(origin.protocol!=='https:' || origin.hostname!=='localhost' || origin.pathname!=='/' || origin.search || origin.hash || origin.username || origin.password) throw new Error('An exact HTTPS localhost origin is required');
const port=Number(origin.port||443);
const root=path.resolve('../..');
const cert=fs.readFileSync(process.env.FINANZAS_TLS_CERT||path.join(root,'.local-tls/cert.pem'));
const key=fs.readFileSync(process.env.FINANZAS_TLS_KEY||path.join(root,'.local-tls/key.pem'));
const app=next({dev:process.env.NODE_ENV!=='production',hostname:'localhost',port});
await app.prepare();
const handler=app.getRequestHandler();
const handlerWithHost=(req,res)=>{
 if(req.headers.host!==origin.host){res.writeHead(403);res.end('Forbidden');return;}
 // No forwarded host/protocol supplied by a browser can override our local origin.
 delete req.headers['x-forwarded-host'];delete req.headers['x-forwarded-proto'];delete req.headers['x-forwarded-port'];
 handler(req,res);
};
const server=https.createServer({cert,key},handlerWithHost);
server.listen(port,'127.0.0.1',()=>console.log(`Finanzas AI: ${origin.origin}`));
server.on('error',()=>{console.error('Could not open the configured local HTTPS listener');process.exit(1);});
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>{server.close(()=>process.exit(0));setTimeout(()=>process.exit(0),2000).unref();});

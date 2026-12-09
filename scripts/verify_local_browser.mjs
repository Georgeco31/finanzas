/** Real financial stack smoke: no registration, messages, generation or embeddings. */
import {createRequire} from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const require=createRequire(path.join(root,'apps/web/package.json'));
const {firefox}=require('playwright');
const profile=fs.mkdtempSync(path.join(root,'.runtime/firefox-smoke-'));
const ca=path.join(root,'.local-tls/ca.pem');
const certutil=process.env.FINANZAS_CERTUTIL||'/opt/homebrew/bin/certutil';
let context;
try{
 execFileSync(certutil,['-N','--empty-password','-d','sql:'+profile]);
 execFileSync(certutil,['-A','-d','sql:'+profile,'-n','Finanzas local CA','-t','C,,','-i',ca]);
 context=await firefox.launchPersistentContext(profile,{headless:true,ignoreHTTPSErrors:false,viewport:{width:1440,height:900}});
 const page=context.pages()[0];
 const response=await page.goto('https://localhost:3000/login');assert.equal(response.status(),200);
 await page.locator('input[type=email]').waitFor();
 const me=await page.evaluate(async()=>{const r=await fetch('/api/auth/me');return r.status;});assert.equal(me,401);
 const csrf=await page.evaluate(async()=>{const r=await fetch('/api/auth/csrf');return {status:r.status,valid:typeof (await r.json()).csrf_token==='string'};});assert.equal(csrf.status,200);assert.ok(csrf.valid);
 const cookie=(await context.cookies()).find(c=>c.name==='__Host-finanzas_session');assert.ok(cookie?.secure&&cookie.httpOnly&&cookie.sameSite==='Strict');
 assert.equal(await page.evaluate(()=>document.cookie.includes('__Host-finanzas_session')),false);
 await page.screenshot({path:path.join(root,'artifacts/final-validation/real-login-desktop.png'),fullPage:true});
 fs.writeFileSync(path.join(root,'artifacts/final-validation/real-browser-smoke.json'),JSON.stringify({tls_verified:true,login:200,proxy_auth_me:me,csrf:200,cookie:{secure:cookie.secure,httpOnly:cookie.httpOnly,sameSite:cookie.sameSite},generation_calls:0,embedding_calls:0},null,2));
 console.log('Real HTTPS browser smoke: PASS (login, BFF, CSRF, protected cookie; no model calls)');
}finally{await context?.close();fs.rmSync(profile,{recursive:true,force:true});}

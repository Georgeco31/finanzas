/** NSS trust belongs only to an ephemeral Firefox profile, never to the OS/browser default. */
import {test as base,expect} from '@playwright/test';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
export const test=base.extend({
 browser:[async({playwright},use)=>{
  const metadata=process.env.FINANZAS_FIXTURE_JSON;
  if(!metadata)throw new Error('Explicit disposable fixture required');
  const fixture=JSON.parse(fs.readFileSync(metadata,'utf8')) as {root:string;ca:string;schema:number};
  if(!path.basename(fixture.root).startsWith('finanzas-phase5-')||fixture.schema!==5||path.resolve(fixture.ca)!==path.join(path.resolve(fixture.root),'ca.pem'))throw new Error('Refusing non-fixture CA');
  const profile=fs.mkdtempSync(path.join(os.tmpdir(),'finanzas-playwright-trust-'));
  const certutil=process.env.FINANZAS_CERTUTIL||'/opt/homebrew/bin/certutil';
  let persistent;
  try{
   execFileSync(certutil,['-N','--empty-password','-d','sql:'+profile]);
   execFileSync(certutil,['-A','-d','sql:'+profile,'-n','Finanzas disposable test CA','-t','C,,','-i',fixture.ca]);
   persistent=await playwright.firefox.launchPersistentContext(profile,{headless:true,ignoreHTTPSErrors:false});
   const browser=persistent.browser();if(!browser)throw new Error('Firefox browser unavailable');
   await use(browser);
  }finally{await persistent?.close();fs.rmSync(profile,{recursive:true,force:true});}
 },{scope:'worker'}]
});
export {expect};

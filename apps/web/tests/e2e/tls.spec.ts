import {test,expect} from './trusted-test';
import fs from 'node:fs';
import path from 'node:path';
import {X509Certificate} from 'node:crypto';
import tls from 'node:tls';
test('TLS rejects an untrusted profile and validates the trusted localhost identity',async({playwright,page,browser})=>{
 const fixture=JSON.parse(fs.readFileSync(process.env.FINANZAS_FIXTURE_JSON!,'utf8'));
 const untrusted=await playwright.firefox.launch({headless:true});
 try{const p=await untrusted.newPage({ignoreHTTPSErrors:false});await expect(p.goto('https://localhost:3000/')).rejects.toThrow(/SEC_ERROR_UNKNOWN_ISSUER|SSL_ERROR/);}finally{await untrusted.close();}
 await page.goto('/login');await expect(page.getByRole('heading',{name:'Retoma la conversación.'})).toBeVisible();
 const ca=new X509Certificate(fs.readFileSync(fixture.ca)),cert=new X509Certificate(fs.readFileSync(fixture.certificate));
 expect(ca.ca).toBe(true);expect(cert.ca).toBe(false);expect(cert.verify(ca.publicKey)).toBe(true);expect(cert.checkHost('localhost')).toBe('localhost');expect(cert.checkHost('other.test')).toBeUndefined();
 const wrongHost=await new Promise<string>(resolve=>{const socket=tls.connect({host:'127.0.0.1',port:3000,servername:'other.test',ca:fs.readFileSync(fixture.ca),rejectUnauthorized:true});socket.on('error',e=>resolve((e as NodeJS.ErrnoException).code||e.message));socket.on('secureConnect',()=>{socket.destroy();resolve('UNEXPECTED_SUCCESS');});});expect(wrongHost).toBe('ERR_TLS_CERT_ALTNAME_INVALID');
 fs.writeFileSync(path.resolve('../../artifacts/phase5/tls.json'),JSON.stringify({browser:'Firefox '+browser.version(),trust:'ephemeral NSS profile only',ignoreHTTPSErrors:false,untrusted_profile_rejected:true,wrong_hostname_rejected:true,ca_fingerprint:ca.fingerprint256,leaf_fingerprint:cert.fingerprint256,leaf_valid_to:cert.validTo,os_trust_modified:false},null,2));
});

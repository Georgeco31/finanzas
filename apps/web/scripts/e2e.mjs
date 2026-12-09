/** Give the test driver's Node TLS client the same explicit temporary CA as Firefox. */
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
const file=process.env.FINANZAS_FIXTURE_JSON;
if(!file)throw new Error('FINANZAS_FIXTURE_JSON must identify the disposable fixture');
const fixture=JSON.parse(fs.readFileSync(file,'utf8'));
if(!path.basename(fixture.root).startsWith('finanzas-phase5-')||fixture.schema!==5||path.resolve(fixture.ca)!==path.join(path.resolve(fixture.root),'ca.pem'))throw new Error('Refusing non-fixture trust');
if(process.env.NODE_TLS_REJECT_UNAUTHORIZED==='0')throw new Error('TLS validation must remain enabled');
const result=spawnSync(process.execPath,[path.resolve('node_modules/playwright/cli.js'),'test',...process.argv.slice(2)],{stdio:'inherit',env:{...process.env,NODE_EXTRA_CA_CERTS:fixture.ca}});
if(result.error)throw result.error;
process.exitCode=result.status??1;

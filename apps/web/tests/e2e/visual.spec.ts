import {test,expect} from './trusted-test';
import AxeBuilder from '@axe-core/playwright';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const evidence=path.resolve('../../artifacts/phase5');
test('visual measurements, mobile auth, keyboard focus and persisted history',async({page})=>{
 const origins:string[]=[];const errors:string[]=[];page.on('request',r=>origins.push(new URL(r.url()).origin));page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error'&&/hydration|hydrating|did not match|server rendered/i.test(m.text()))errors.push(m.text());});
 const skill=process.env.FINANZAS_TASTE_SKILL||path.join(os.homedir(),'.codex/skills/design-taste-frontend');
 const probes=await import(pathToFileURL(path.join(skill,'scripts/lib/probe.mjs')).href);
 const rules=await import(pathToFileURL(path.join(skill,'scripts/lib/rules.mjs')).href);
 await page.setViewportSize({width:390,height:844});await page.goto('/login');await page.screenshot({path:path.join(evidence,'login-mobile.png')});
 await page.getByRole('link',{name:'Crear una cuenta',exact:true}).click();await page.screenshot({path:path.join(evidence,'register-mobile.png')});
 const authAxe=await new AxeBuilder({page}).analyze();fs.writeFileSync(path.join(evidence,'axe-register-mobile.json'),JSON.stringify(authAxe,null,2));expect(authAxe.violations).toEqual([]);
 await page.getByLabel('Correo electrónico',{exact:true}).fill(`visual-${Date.now()}@phase5.test`);await page.getByLabel('Contraseña',{exact:true}).fill('Frase controlada de prueba 2026');await page.getByRole('button',{name:'Crear cuenta',exact:true}).click();await expect(page.getByRole('heading',{name:'Nueva consulta',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Abrir historial',exact:true}).click();await expect(page.getByRole('button',{name:'Cerrar historial',exact:true})).toBeFocused();
 for(let i=0;i<12;i++){await page.keyboard.press('Tab');expect(await page.getByRole('dialog').evaluate(el=>el.contains(document.activeElement))).toBe(true);}
 await page.keyboard.press('Escape');await expect(page.getByRole('button',{name:'Abrir historial',exact:true})).toBeFocused();expect(await page.getByRole('button',{name:'Abrir historial',exact:true}).evaluate(el=>getComputedStyle(el).outlineWidth)).toBe('2px');
 const input=page.getByLabel('Mensaje para Finanzas AI');await input.fill('HERRAMIENTA_CONTROLADA');await input.press('Enter');await expect(page.locator('.run-state')).toHaveAttribute('data-state',/pending|active/);await page.screenshot({path:path.join(evidence,'streaming-mobile.png')});await expect(page.locator('.run-state')).toHaveAttribute('data-state','completed',{timeout:20000});
 const title=await page.locator('.chat-header h1').innerText();await page.reload();await expect(page.getByRole('heading',{name:'Nueva consulta',exact:true})).toBeVisible();await page.getByRole('button',{name:'Abrir historial',exact:true}).click();await page.getByRole('button',{name:'Abrir conversación: '+title,exact:true}).click();await expect(page.locator('.markdown table')).toBeVisible();await expect(page.locator('.assistant-message')).toHaveCount(1);
 const measurements=[];
 for(const width of [1440,951,768,390]){
  await page.setViewportSize({width,height:900});await page.evaluate(()=>document.fonts.ready);await page.locator('.thread').evaluate(el=>el.scrollTop=0);
  await expect(page.getByRole('button',{name:'Ir al último mensaje',exact:true})).toBeVisible();const bounds=await page.evaluate(()=>({button:document.querySelector('.jump-latest')!.getBoundingClientRect().toJSON(),thread:document.querySelector('.thread')!.getBoundingClientRect().toJSON(),composer:document.querySelector('.composer-area')!.getBoundingClientRect().toJSON()}));expect(bounds.button.top).toBeGreaterThanOrEqual(bounds.thread.bottom);expect(bounds.button.bottom).toBeLessThanOrEqual(bounds.composer.top);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);expect(await page.evaluate(()=>document.fonts.check('14px Manrope'))).toBe(true);
  const metrics=await page.evaluate(probes.probe);const app=await page.evaluate(probes.app);const layout=await page.evaluate(probes.layout);
  const findings=[...rules.judge(metrics,{width}).filter((f:{id:string})=>!rules.APP_SKIP.has(f.id)),...rules.judgeApp(app,metrics,{width})];
  const colorViolations=await page.evaluate(()=>{const bad:string[]=[];for(const el of document.querySelectorAll('*')){const r=el.getBoundingClientRect();if(!r.width||!r.height)continue;for(const pseudo of [null,'::placeholder']){if(pseudo&&!(el instanceof HTMLInputElement||el instanceof HTMLTextAreaElement))continue;const style=getComputedStyle(el,pseudo);for(const property of ['color','backgroundColor','borderTopColor'] as const){if(property==='borderTopColor'&&(style.borderTopStyle==='none'||parseFloat(style.borderTopWidth)===0))continue;const c=style[property].match(/^rgba?\((\d+),\s*(\d+),\s*(\d+)/);if(c&&(c[1]!==c[2]||c[2]!==c[3]))bad.push(el.tagName+':'+property+':'+style[property]);}}}return [...new Set(bad)];});expect(colorViolations).toEqual([]);
  measurements.push({width,jumpBounds:bounds,engine:'Firefox / Playwright adapter, original Taste probes and rules',metrics,app,layout,findings,colorViolations});await page.screenshot({path:path.join(evidence,`review-${width}.png`)});
 }
 await page.emulateMedia({reducedMotion:'reduce'});const reduced=await page.getByRole('button',{name:'Enviar mensaje',exact:true}).evaluate(el=>({transition:getComputedStyle(el).transitionDuration,animation:getComputedStyle(el).animationName}));expect(reduced.transition).toBe('0s');expect(reduced.animation).toBe('none');await expect(page.locator('.markdown table')).toBeVisible();
 expect(errors).toEqual([]);expect(origins.every(origin=>origin===(process.env.FINANZAS_WEB_ORIGIN||'https://localhost:3000'))).toBe(true);fs.writeFileSync(path.join(evidence,'visual-browser-security.json'),JSON.stringify({origins,page_errors_or_hydration:errors,direct_agentos_requests:0},null,2));
 fs.writeFileSync(path.join(evidence,'taste-browser.json'),JSON.stringify({measurements,reducedMotion:reduced,keyboard:{focusTrap:true,escapeReturnsFocus:true,visibleOutline:'2px'},persistentSessionAfterReload:true,historyReadAfterReload:true},null,2));
});

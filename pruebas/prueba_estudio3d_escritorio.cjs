'use strict';
// Se ejecuta sobre la carpeta preparada con demo3d.json o sobre el app.asar final.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { _electron } = require('playwright');
const { expect } = require('playwright/test');
const salida = fs.mkdtempSync(path.join(os.tmpdir(), 'elocuente-visor-'));
console.log('Capturas en', salida);
let app;
async function main() {
  const env = {...process.env};
  delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({
    executablePath:path.resolve(process.argv[2]),
    args:[path.resolve(process.argv[3]), '--user-data-dir='+path.join(salida,'perfil')],env
  });
  const w=await app.firstWindow(), errores=[];
  w.setDefaultTimeout(14000);
  w.on('pageerror',e=>errores.push(e.message));
  await w.locator('#irProtocolo').click();
  const f=w.frameLocator('#protocolo');
  await f.locator('#menuPlan > summary').click(); await f.locator('#bDemo3D').click();
  const lienzo=f.locator('#v3Canvas');
  await expect(lienzo).toBeVisible();
  await expect(f.locator('#v3Titulo')).toContainText('simulada');
  for (const [tipo,n] of Object.entries({lesion:1,cerebro:1,fmri:4,tracto:4}))
    await expect(f.locator('#v3Capas [data-tipo='+tipo+']')).toHaveCount(n);
  const muestra=()=>lienzo.evaluate(el=>{
    const px=el.getContext('2d').getImageData(0,0,el.width,el.height).data;
    let total=0;
    for (let i=3;i<px.length;i+=64) total+=px[i];
    return total;
  });
  await expect.poll(muestra).toBeGreaterThan(100000);
  const inicial=await muestra();
  await w.screenshot({path:path.join(salida,'Estudio3D.png')});
  const rect=await lienzo.boundingBox();
  await w.mouse.move(rect.x+rect.width*.4,rect.y+rect.height*.5);
  await w.mouse.down();
  await w.mouse.move(rect.x+rect.width*.61,rect.y+rect.height*.6,{steps:5});
  await w.mouse.up();
  await expect.poll(muestra).not.toBe(inicial);
  await f.locator('#v3Vista').selectOption('superior');
  await f.locator('#v3Corte').fill('40');
  await expect(f.locator('#v3Prof')).toHaveText('40 %');
  await f.locator('#v3Foco').click();
  await expect(f.locator('#v3Escala')).not.toHaveText('100 %');
  await f.locator('#v3Solo').click();
  await expect(f.locator('#v3Capas :checked')).toHaveCount(1);
  await f.locator('#v3Capas [data-tipo=tracto]').first().check();
  await f.locator('#v3Capas [data-tipo=fmri]').first().check();
  await f.locator('#v3Capas [data-tipo=lesion]').check();
  await expect(f.locator('#v3Capas :checked')).toHaveCount(4);
  await f.locator('#v3Reset').click();
  await expect(f.locator('#v3Valor')).toHaveText('42 %');
  await f.locator('#v3Salir').click();
  await expect(lienzo).toHaveCount(0);
  await w.locator('#irPostproceso').click();
  const post=w.frameLocator('#postproceso');
  await post.locator('#bDemo3D').click();
  await expect(post.locator('#v3Canvas')).toBeVisible();
  await post.locator('#v3Salir').click();
  await expect(post.locator('#v3Dialogo')).toHaveCount(0);
  assert.deepEqual(errores,[]);
  console.log('Visor de ambos módulos, giro, orientación, corte, foco y capas comprobados.');
}
main().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{if(app)await app.close();});

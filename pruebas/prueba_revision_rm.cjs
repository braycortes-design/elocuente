'use strict';
// Prueba en la app preparada o firmada. No sube series ni escribe imágenes del paciente.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { _electron }=require('playwright');
const { expect }=require('playwright/test');

async function prueba() {
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'elocuente-editor-'));
  const env={...process.env};
  delete env.ELECTRON_RUN_AS_NODE;
  const app=await _electron.launch({
    executablePath:path.resolve(process.argv[2]),
    args:[path.resolve(process.argv[3]), '--user-data-dir='+path.join(tmp,'perfil')],env
  });
  try {
    const w=await app.firstWindow(),errores=[];
    w.on('pageerror',e=>errores.push(e.message));
    await w.locator('#irProtocolo').click();
    const p=w.frameLocator('#protocolo');
    await p.locator('#tgPanel summary').first().click();
    await expect(p.locator('#tgEntradas [data-serie]:visible')).toHaveCount(2);
    await p.locator('#tgMetodo').selectOption('glioma_adulto_previo');
    await expect(p.locator('#tgEntradas [data-serie]:visible')).toHaveCount(4);
    await expect(p.locator('#tgEnviar')).toBeDisabled();
    const host=p.locator('#tgPanel');
    await host.evaluate(()=>{
      const dim=[24,30,36], n=24*30*36;
      const mascarilla=new Uint8Array(n), base=mascarilla.slice(), cerebro=mascarilla.slice();
      const centro=12+24*(15+30*18);
      mascarilla[centro]=1;
      for(let i=0;i<n;i++){
        base[i]=i%180+40;
        cerebro[i]=+(i%24>2);
      }
      const serializar=a=>btoa(String.fromCharCode(...a));
      const datos={dim,paso:2,mascara:serializar(mascarilla),cerebro:serializar(cerebro),
        etiquetas:serializar(mascarilla),regiones:[{nombre:"Zona 1 · BAMF",codigo:1,volumen_ml:.008}],
        series:{t1:serializar(base),flair:serializar(base)}};
      window.ensayoRM=datos;
      window.revisarMascara(datos,m=>{window.salidaPrueba=Array.from(m.keys()).filter(i=>m[i]);});
    });
    const lienzo=p.locator('#edLienzo');
    await expect(p.locator('#edClase')).toBeChecked();
    await expect(p.locator('#edAplicar')).toBeDisabled();
    await p.locator('#edRadio').fill('1');
    await p.locator('#edPlano').selectOption({index:1});
    // En coronal se invierte el eje superior. El clic debe quedar en (7,15,16).
    const caja=await lienzo.boundingBox();
    await lienzo.click({position:{x:caja.width*7.5/24,y:caja.height*19.5/36}});
    await expect(p.locator('#edClase')).toBeDisabled();
    await expect(p.locator('#edVol')).toContainText('6 vóxeles');
    await p.locator('#edDeshacer').click();
    await expect(p.locator('#edAplicar')).toBeDisabled();
    await p.locator('#edRehacer').click();
    await p.locator('#edAplicar').click();
    const centro=7+24*(15+30*16);
    const esperados=[centro,centro+1,centro-1,centro+720,centro-720,12+24*(15+30*18)];
    assert.deepEqual(await host.evaluate(()=>window.salidaPrueba),esperados.sort((a,b)=>a-b));
    await expect(lienzo).toHaveCount(0);
    await host.evaluate(()=>{
      const d=window.ensayoRM;
      d.series.previa=d.series.t1;
      window.revisarMascara(d,()=>{window.confirmado=true;},true);
    });
    await expect(p.locator('#edHerramientas')).toBeHidden();
    await expect(p.locator('#edAplicar')).toBeDisabled();
    await p.locator('#edConfirmar').check();
    await p.locator('#edAplicar').click();
    assert.equal(await host.evaluate(()=>window.confirmado),true);
    assert.deepEqual(errores,[]);
    console.log('OK perfiles, pincel coronal, índices RAS, deshacer, etiquetas y confirmación de registro.');
  } finally {await app.close();}
}
prueba().catch(error=>{console.error(error);process.exitCode=1;});

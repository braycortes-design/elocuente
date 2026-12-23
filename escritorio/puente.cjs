const { contextBridge, ipcRenderer } = require("electron");

if (location.href === "elocuente://app/index.html") {
  contextBridge.exposeInMainWorld("proyeccion", {
    mac: process.platform === "darwin",
    pantallas: () => ipcRenderer.invoke("pantallas"),
    proyectar: id => ipcRenderer.invoke("proyectar", id),
    conectar: (servidor, clave) => ipcRenderer.invoke("conectar", servidor, clave),
    personal: () => ipcRenderer.invoke("personal"),
    guardarPrevia: json => ipcRenderer.invoke("guardar-previa", json),
    demo3d: () => ipcRenderer.invoke("demo3d"),
    desconectar: () => ipcRenderer.invoke("desconectar"),
    version: () => ipcRenderer.invoke("version"),
    buscarVersion: () => ipcRenderer.invoke("buscar-version"),
    bajarVersion: () => ipcRenderer.invoke("bajar-version"),
    pacienteAbierto: () => ipcRenderer.invoke("paciente-abierto"),
    reiniciar: () => ipcRenderer.invoke("reiniciar"),
    alVersion: fn => ipcRenderer.on("version", (_e, estado) => fn(estado)),
    alPedirActualizar: fn => ipcRenderer.on("actualizar-ya", () => fn()),
    informe: id => ipcRenderer.invoke("informe", id),
    alProyectar: fn => ipcRenderer.on("proyeccion", (_e, estado) => fn(estado)),
    alCambiar: fn => ipcRenderer.on("pantallas-cambiaron", () => fn())
  });
}

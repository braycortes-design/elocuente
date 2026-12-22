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
    informe: id => ipcRenderer.invoke("informe", id),
    alProyectar: fn => ipcRenderer.on("proyeccion", (_e, estado) => fn(estado)),
    alCambiar: fn => ipcRenderer.on("pantallas-cambiaron", () => fn())
  });
}

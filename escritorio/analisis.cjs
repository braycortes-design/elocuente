"use strict";
// Cliente de la API de la Spark. Se conserva una única conexión lógica por sesión.
const http = require("node:http");
const https = require("node:https");
const { isIPv4 } = require("node:net");
const { Readable } = require("node:stream");
const { X509Certificate } = require("node:crypto");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const tls = require("node:tls");

// La edición personal contiene únicamente el certificado público de la Spark.
// El servidor identifica cada equipo por su nodo de Tailscale, sin contraseña en el ZIP.
function perfilPersonal() {
  let pem;
  try { pem = readFileSync(path.join(__dirname, "servidor.pem"), "utf8"); }
  catch (e) { if (e.code === "ENOENT") return null; throw e; }
  const cert = new X509Certificate(pem);
  const ip = cert.subjectAltName?.match(/^IP Address:([0-9.]+)$/)?.[1];
  if (!ip || !isIPv4(ip) || !destino(ip)) throw new Error("Servidor personal inválido");
  return { origen: "https://" + ip + ":8794", pem, cert };
}
const perfil = perfilPersonal();

function destino(valor) {
  if (typeof valor !== "string" || !valor.trim()) throw new Error("Falta la dirección.");
  const direccion = valor.trim();
  const url = new URL(direccion.includes("://") ? direccion : "http://" + direccion);
  const { hostname, protocol, port } = url;
  if (url.username || url.password || url.pathname !== "/" || url.search || url.hash)
    throw new Error("Escribe solo la dirección del servidor.");
  const [a, b] = hostname.split(".").map(Number);
  const tail = isIPv4(hostname) && a === 100 && b >= 64 && b < 128;
  if (protocol === "http:" && hostname === "localhost" && Number(port) >= 1024) return url.origin;
  if (protocol === "http:" && (tail || hostname === "localhost") && (!port || port === "8790"))
    url.port = "8790";
  else if (protocol === "https:" && /^[a-z0-9.-]+\.ts\.net$/.test(hostname) && (!port || port === "8791"))
    url.port = "8791";
  else throw new Error("Usa la dirección privada del servidor de análisis.");
  return url.origin;
}

function permitido(method, ruta) {
  if (ruta === "/api/topografias") return method === "POST";
  const topografia = /^\/api\/topografias\/[0-9a-f]{16}\/(.+)$/.exec(ruta);
  if (topografia) {
    if (method === "POST") return topografia[1] === "analizar";
    if (method === "GET") return topografia[1] === "estado";
    return method === "PUT" && (/^archivos\/(t1|flair|t2|t1c)\/[0-9]{1,9}\.(?:nii(?:\.gz)?|dcm)$/.test(topografia[1])
      || ["archivos/opciones/1.json","archivos/correccion/1.bin","archivos/anterior/1.eloc"].includes(topografia[1]));
  }
  if (method === "POST" && ["/api/demo", "/api/casos", "/api/asistente"].includes(ruta)) return true;
  const caso = /^\/api\/casos\/[0-9a-f]{16}\/(.+)$/.exec(ruta);
  if (!caso) return false;
  const accion = caso[1];
  if (method === "GET") return ["estado", "dicom.zip", "escena"].includes(accion);
  if (method === "POST") return ["analizar", "pacs"].includes(accion);
  if (method !== "PUT" || !/^archivos\/(t1|dwi|lesion|flair|bold_inverso|bold\d{1,2}|physlog\d{1,2})\/.+$/.test(accion)) return false;
  return accion.split("/").every(p => {
    const nombre = decodeURIComponent(p);
    return nombre && nombre !== "." && nombre !== ".." && !/[/\\\0]/.test(nombre);
  });
}

const error = (status, mensaje) => Response.json({ error: mensaje }, { status });
let conexion = null, generacion = 0;
function desconectar() { generacion++; conexion = null; }
function informe(id) {
  if (!conexion || typeof id !== "string" || !/^[0-9a-f]{16}$/.test(id)) return null;
  return conexion.origen + "/casos/" + id + "/reporte/";
}

// Content-Length es obligatorio para el servidor. Se transmiten los archivos por bloques.
function peticion({ origen, clave, personal }, ruta, method, cuerpo, bytes) {
  return new Promise((resolve, reject) => {
    const cliente = origen.startsWith("https:") ? https : http;
    const headers = personal ? { "X-Elocuente": "escritorio" } : { "X-Clave": clave };
    const confianza = personal ? { ca: perfil.pem, checkServerIdentity(host, certificado) {
      return tls.checkServerIdentity(host, certificado) ||
        (certificado.fingerprint256 !== perfil.cert.fingerprint256 ? new Error("Identidad de Spark incorrecta") : undefined);
    } } : {};
    if (cuerpo) {
      headers["Content-Length"] = String(bytes);
      headers["Content-Type"] = method === "PUT" ? "application/octet-stream" : "application/json";
    }
    const req = cliente.request(origen + ruta, { method, headers, ...confianza }, res => {
      if (res.statusCode >= 300 && res.statusCode < 400) {
        res.resume();
        resolve(error(502, "El servidor intentó redirigir la solicitud."));
        return;
      }
      const tipo = ruta.endsWith("/dicom.zip") && res.statusCode === 200 ? "application/zip" : "application/json";
      resolve(new Response(Readable.toWeb(res), { status: res.statusCode,
        headers: { "Content-Type": tipo, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } }));
    });
    req.setTimeout(ruta === "/api/salud" ? 10000 : 120000, () => req.destroy(new Error("Tiempo agotado")));
    req.once("error", reject);
    if (cuerpo) Readable.fromWeb(cuerpo).on("error", () => req.destroy()).pipe(req);
    else req.end();
  });
}

async function conectar(valor, clave) {
  desconectar();
  let origen;
  try { origen = destino(valor); }
  catch { return { error: "Escribe la IP de Tailscale de la Spark o su dirección HTTPS privada." }; }
  if (typeof clave !== "string" || !clave || /[\r\n]/.test(clave)) return { error: "Escribe la clave de análisis." };
  return comprobar({ origen, clave });
}

async function personal() {
  if (!perfil) return null;
  desconectar();
  return comprobar({ origen: perfil.origen, personal: true });
}

async function comprobar(sesion) {
  const version = generacion;
  try {
    const respuesta = await peticion(sesion, "/api/salud", "GET");
    if (!respuesta.ok) {
      await respuesta.body.cancel();
      return { error: respuesta.status === 401 ? "Clave incorrecta." : "El servidor no aceptó la conexión." };
    }
    const salud = await respuesta.json();
    if (salud.ok !== true) throw new Error();
    if (version !== generacion) return { error: "Se cambió de conexión." };
    conexion = sesion;
    return { origen:sesion.origen, salud, personal:!!sesion.personal };
  } catch { return { error: "No responde. Revisa Tailscale y la dirección de la Spark." }; }
}

async function api(request) {
  if (!conexion) return error(401, "Conecta la Spark para analizar.");
  try {
    const { pathname, search } = new URL(request.url);
    const { method, body, headers } = request;
    if (search || !permitido(method, pathname)) return error(403, "Operación no disponible.");
    if (pathname.startsWith("/api/topografias") && !conexion.personal)
      return error(403, "Conecta la Spark vinculada a este equipo para revisar la topografía.");
    const bytes = Number(headers.get("X-Bytes"));
    if (body && (!Number.isSafeInteger(bytes) || bytes < 0)) return error(400, "Tamaño incorrecto.");
    return await peticion(conexion, pathname, method, body, bytes);
  } catch { return error(502, "Se perdió la conexión con la Spark."); }
}
function certificadoInforme(url, host, pem) {
  if (!perfil || new URL(url).origin !== perfil.origen || new URL(url).hostname !== host) return false;
  try { return new X509Certificate(pem).fingerprint256 === perfil.cert.fingerprint256; }
  catch { return false; }
}
// Las versiones nuevas sólo se piden a la Spark vinculada, con su certificado; nunca a un servidor con clave.
const deLaSpark = perfil && (ruta => peticion({ origen: perfil.origen, personal: true }, ruta, "GET"));
module.exports = { deLaSpark, conectar, personal, desconectar, api, informe, destino, permitido, certificadoInforme };

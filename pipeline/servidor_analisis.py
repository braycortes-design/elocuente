#!/usr/bin/env python3
"""Elocuente: servidor de análisis de la suite prequirúrgica (corre en el servidor de análisis de la red privada).

La consola de paradigmas sube aquí las series del caso y pide el análisis; este servidor arma el caso,
lo pone en cola, lanza suite.py y responde el avance etapa por etapa. Al terminar sirve el reporte
navegable y el DICOM (zip o envío al PACS).

Seguridad: la API pide la clave del archivo de configuración en el encabezado X-Clave. El reporte de un
caso se sirve sin clave en /casos/<id>/reporte/, donde <id> son 16 caracteres al azar (como un enlace
privado). Pensado para la red de Tailscale; no exponer a internet.

Uso:  python3 servidor_analisis.py   [--puerto 8790]
Config: ~/.config/suite_fmri/config.json  (se crea con una clave nueva la primera vez)
  {"clave": "...", "escuchar": "0.0.0.0", "puerto": 8790,
   "pacs": {"host": "10.0.0.5", "puerto": 104, "aet": "SUITEFMRI", "aec": "PACS"}}
"""
import argparse
import http.server
import glob
import json
import mimetypes
import math
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
H = os.path.expanduser("~")
CASOS = os.environ.get("SUITE_CASOS", f"{H}/casos/suite")
APP = os.path.join(os.path.dirname(AQUI), "app")
CONFIG = f"{H}/.config/suite_fmri/config.json"
PYD = f"{H}/venvs/dipy/bin/python"
ROLES = re.compile(r"^(t1|dwi|lesion|flair|bold_inverso|bold\d{1,2}|physlog\d{1,2})$")
ID = re.compile(r"^[0-9a-f]{16}$")
# Programa de AFNI/FSL/DIPY que aparece en la bitácora → qué está haciendo, para la consola.
PASOS = [("3dToutcount", "buscando volúmenes fuera de equilibrio"), ("3dTshift", "corrigiendo el tiempo de corte"),
         ("align_epi_anat", "registrando el EPI al T1"), ("3dvolreg", "corrigiendo el movimiento"),
         ("3dmerge", "suavizando"), ("3dAutomask", "armando la máscara"), ("3dTstat", "escalando la señal"),
         ("3dDeconvolve", "armando la matriz de diseño"), ("3dREMLfit", "ajustando el GLM con REML"),
         ("apqc", "generando el control de calidad de AFNI"), ("figuras", "dibujando figuras"),
         ("dcm2niix", "convirtiendo DICOM"), ("bet", "quitando el cráneo"), ("fast", "segmentando sustancia gris y blanca"),
         ("p9_fsl", "repitiendo el análisis con FSL FEAT"),
         ("flirt", "registro lineal al MNI"), ("fnirt", "registro no lineal al MNI"), ("invwarp", "invirtiendo la deformación"),
         ("Tensor", "ajustando el tensor"), ("CSD", "deconvolución esférica"), ("semillas", "siguiendo fibras"),
         ("--action=rec", "reconstruyendo la difusión con DSI Studio"), ("--action=atk", "siguiendo fibras con DSI Studio")]

cola = queue.Queue()
en_cola = []          # ids en espera, en orden
corriendo = [None]


def cargar_config():
    if not os.path.exists(CONFIG):
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        json.dump({"clave": secrets.token_urlsafe(9), "escuchar": "0.0.0.0", "puerto": 8790, "pacs": None},
                  open(CONFIG, "w"), indent=1)
        os.chmod(CONFIG, 0o600)
    return json.load(open(CONFIG))


def trabajador():
    while True:
        cid = cola.get()
        if cid in en_cola:
            en_cola.remove(cid)
        corriendo[0] = cid
        d = os.path.join(CASOS, cid)
        with open(os.path.join(d, "suite.log"), "w") as log:
            subprocess.run([PYD, "-W", "ignore", os.path.join(AQUI, "suite.py"), d], stdout=log, stderr=subprocess.STDOUT)
        corriendo[0] = None


def encolar(cid):
    json.dump({"estado": "en_cola", "etapas": []}, open(os.path.join(CASOS, cid, "estado.json"), "w"))
    en_cola.append(cid)
    cola.put(cid)


def ultimo_paso(log):
    """Última acción reconocible de la bitácora de la etapa en curso, en palabras."""
    try:
        with open(log, "rb") as f:
            f.seek(0, 2); f.seek(max(0, f.tell() - 60000))
            txt = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    mejor, pos = None, -1
    for clave, frase in PASOS:
        p = txt.rfind(clave)
        if p > pos:
            mejor, pos = frase, p
    return mejor


def zip_dicom(d):
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for raiz, _, archivos in os.walk(d):
            for a in archivos:
                z.write(os.path.join(raiz, a), os.path.relpath(os.path.join(raiz, a), os.path.dirname(d)))
    return tmp.name


_nombre_ts = [None, 0.0]


def nombre_tailscale():
    """Nombre MagicDNS completo de esta máquina (p. ej. maquina.tailnet.ts.net); cacheado 60 s."""
    if time.time() - _nombre_ts[1] > 60:
        try:
            out = subprocess.run(["tailscale", "status", "--self", "--json"], capture_output=True, text=True, timeout=4).stdout
            _nombre_ts[0] = (json.loads(out)["Self"]["DNSName"] or "").rstrip(".") or None
        except Exception:
            pass
        _nombre_ts[1] = time.time()
    return _nombre_ts[0]


class Manejador(http.server.BaseHTTPRequestHandler):
    server_version = "Elocuente/1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # sin rutas de pacientes en la terminal: sólo método y código
        sys.stderr.write(f"{time.strftime('%H:%M:%S')} {self.command} {self.path.split('?')[0][:60]} {args[1] if len(args) > 1 else ''}\n")

    # ---------------------------------------------------------------- respuestas
    def cabeceras_cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "X-Clave, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def json_(self, obj, codigo=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.cabeceras_cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def archivo(self, ruta, nombre_descarga=None):
        if not os.path.isfile(ruta):
            return self.json_({"error": "no existe"}, 404)
        tipo = mimetypes.guess_type(ruta)[0] or "application/octet-stream"
        if ruta.endswith((".html", ".js", ".css", ".json", ".txt")):
            tipo += "; charset=utf-8"
        self.send_response(200)
        self.cabeceras_cors()
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(os.path.getsize(ruta)))
        self.send_header("Cache-Control", "no-cache")
        if nombre_descarga:
            self.send_header("Content-Disposition", f'attachment; filename="{nombre_descarga}"')
        self.end_headers()
        with open(ruta, "rb") as f:
            shutil.copyfileobj(f, self.wfile)

    def autorizado(self):
        if secrets.compare_digest(self.headers.get("X-Clave", ""), self.server.config["clave"]):
            return True
        self.json_({"error": "clave incorrecta"}, 401)
        return False

    def cuerpo_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def estatico(self, base, rel):
        ruta = os.path.realpath(os.path.join(base, rel or "index.html"))
        if not ruta.startswith(os.path.realpath(base) + os.sep):
            return self.json_({"error": "ruta"}, 403)
        if os.path.isdir(ruta):
            ruta = os.path.join(ruta, "index.html")
        return self.archivo(ruta)

    # ---------------------------------------------------------------- verbos
    def do_OPTIONS(self):
        self.send_response(204)
        self.cabeceras_cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        partes = [urllib.parse.unquote(x) for x in p.strip("/").split("/")]
        if p == "/favicon.ico":
            self.send_response(204); self.send_header("Content-Length", "0"); self.end_headers()
            return
        if p in ("/", "/app"):
            self.send_response(302); self.send_header("Location", "/app/index.html"); self.send_header("Content-Length", "0"); self.end_headers()
            return
        if partes[0] == "app":
            return self.estatico(APP, "/".join(partes[1:]))
        if partes[0] == "casos" and len(partes) >= 3 and ID.match(partes[1]) and partes[2] == "reporte":
            return self.estatico(os.path.join(CASOS, partes[1], "reporte"), "/".join(partes[3:]))
        if p == "/nombre":  # público: nombre MagicDNS actual de la máquina (para armar la liga HTTPS)
            return self.json_({"dns": nombre_tailscale()})
        if partes[0] != "api" or not self.autorizado():
            return None if partes[0] == "api" else self.json_({"error": "no existe"}, 404)
        if partes[1:] == ["salud"]:
            import suite
            demo = os.path.isfile(suite.manifiesto_demo()["t1"])
            return self.json_({"ok": True, "nombre": "Elocuente", "demo": demo,
                               "pacs": bool(self.server.config.get("pacs")), "ocupado": bool(corriendo[0]), "en_cola": len(en_cola)})
        if len(partes) >= 4 and partes[1] == "casos" and ID.match(partes[2]):
            d = os.path.join(CASOS, partes[2])
            if not os.path.isdir(d):
                return self.json_({"error": "no existe el caso"}, 404)
            if partes[3] == "estado":
                try:
                    e = json.load(open(os.path.join(d, "estado.json")))
                except (OSError, ValueError):
                    e = {"estado": "preparando", "etapas": []}
                if e.get("estado") == "en_cola":
                    e["delante"] = en_cola.index(partes[2]) + (1 if corriendo[0] else 0) if partes[2] in en_cola else 0
                act = next((x for x in e.get("etapas", []) if x.get("estado") == "corriendo"), None)
                if act and act.get("log"):
                    e["paso"] = ultimo_paso(act["log"])
                for x in e.get("etapas", []):
                    x.pop("log", None)
                e["ahora"] = time.time()
                if e.get("reporte"):
                    e["reporte_url"] = f"/casos/{partes[2]}/reporte/"
                return self.json_(e)
            if partes[3] == "dicom.zip":
                z = zip_dicom(os.path.join(d, "dicom"))
                try:
                    return self.archivo(z, "suite_dicom.zip")
                finally:
                    os.remove(z)
        return self.json_({"error": "no existe"}, 404)

    def do_PUT(self):
        partes = [urllib.parse.unquote(x) for x in urllib.parse.urlparse(self.path).path.strip("/").split("/")]
        if not self.autorizado():
            return
        # /api/casos/<id>/archivos/<rol>/<ruta relativa>
        if len(partes) < 6 or partes[:2] != ["api", "casos"] or not ID.match(partes[2]) or partes[3] != "archivos" or not ROLES.match(partes[4]):
            return self.json_({"error": "ruta"}, 400)
        base = os.path.join(CASOS, partes[2], "entradas", partes[4])
        ruta = os.path.realpath(os.path.join(base, *partes[5:]))
        if not ruta.startswith(os.path.realpath(base) + os.sep) or not os.path.isdir(os.path.join(CASOS, partes[2])):
            return self.json_({"error": "ruta"}, 400)
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        n = int(self.headers.get("Content-Length") or 0)
        with open(ruta, "wb") as f:
            while n > 0:
                b = self.rfile.read(min(n, 1 << 20))
                if not b:
                    break
                f.write(b); n -= len(b)
        self.json_({"ok": True})

    def do_POST(self):
        partes = urllib.parse.urlparse(self.path).path.strip("/").split("/")
        if not self.autorizado():
            return
        if partes == ["api", "asistente"]:
            import asistente
            return asistente.atender(self)
        if partes == ["api", "demo"]:
            import suite
            cid = secrets.token_hex(8)
            d = os.path.join(CASOS, cid); os.makedirs(d)
            m = suite.manifiesto_demo(); m["id"] = cid
            json.dump(m, open(os.path.join(d, "caso.json"), "w"), indent=1, ensure_ascii=False)
            encolar(cid)
            return self.json_({"id": cid})
        if partes == ["api", "casos"]:
            q = self.cuerpo_json()
            corr = q.get("corridas") or []
            if not corr or len(corr) > 12:
                return self.json_({"error": "hace falta al menos una corrida"}, 400)
            cid = secrets.token_hex(8)
            d = os.path.join(CASOS, cid); os.makedirs(os.path.join(d, "entradas"))
            etq = re.sub(r"[^A-Za-z0-9-]", "", q.get("etiqueta") or "")[:24] or "CASO"
            m = {"id": cid, "etiqueta": etq, "blur": 4, "t1": "entradas/t1", "corridas": [], "dwi": None,
                 "descripcion": f"Caso {etq}", "creado": time.strftime("%Y-%m-%d %H:%M")}
            for i, c in enumerate(corr):
                e = None
                if c.get("events_tsv"):
                    e = f"entradas/bold{i}_events.tsv"
                    open(os.path.join(d, e), "w").write(c["events_tsv"])
                dom = c.get("dominio") if c.get("dominio") in ("lenguaje", "motor", "visual", "reposo") else "motor"
                m["corridas"].append({"nombre": str(c.get("nombre") or f"Corrida {i + 1}")[:80], "dominio": dom,
                                      "paradigma": re.sub(r"[^A-Za-z0-9_]", "", c.get("paradigma") or "")[:30],
                                      "bold": f"entradas/bold{i}", "events": e, "tr": float(c["tr"]) if c.get("tr") is not None else None})
                si = c.get("sincronia") or {}
                if isinstance(si, dict) and si:
                    try:
                        pulsos = [{"t": float(p["t"]), "origen": str(p["origen"])[:24]}
                                  for p in si.get("pulsos") or []]
                        if any(not math.isfinite(p["t"]) for p in pulsos):
                            raise ValueError
                        m["corridas"][-1]["sincronia"] = {
                            "triggers": int(si.get("triggers") or 0), "detenida": bool(si.get("detenida")),
                            "simulada": bool(si.get("simulada")), "pulsos": pulsos}
                    except (ValueError, KeyError, TypeError, OverflowError):
                        return self.json_({"error": "registro de pulsos inválido"}, 400)
                de = c.get("desempeno") or {}
                if de.get("hizo_tarea") in ("si", "parcial", "no"):
                    m["corridas"][-1]["desempeno"] = {
                        "entrenado": bool(de.get("entrenado")), "hizo_tarea": de["hizo_tarea"],
                        "fuente": str(de.get("fuente") or "observación")[:40], "nota": str(de.get("nota") or "")[:200]}
            if (q.get("indicacion") or "").strip():
                m["indicacion"] = str(q["indicacion"]).strip()[:200]
            if q.get("mano_dominante") in ("diestro", "zurdo", "ambidiestro"):
                m["mano_dominante"] = q["mano_dominante"]
            if q.get("estimulos_comprobados"):
                m["estimulos_comprobados"] = True
            for opcion in ("mppca", "mriqc", "corteza", "previa_revisada"):
                if q.get(opcion) is True:
                    m[opcion] = True
            if q.get("orden_cortes") in ("ascendente", "descendente", "impares_pares", "pares_impares"):
                m["orden_cortes"] = q["orden_cortes"]
                m["multibanda"] = max(1, min(8, int(q.get("multibanda") or 1)))
            json.dump(m, open(os.path.join(d, "caso.json"), "w"), indent=1, ensure_ascii=False)
            return self.json_({"id": cid})
        if len(partes) == 4 and partes[:2] == ["api", "casos"] and ID.match(partes[2]):
            d = os.path.join(CASOS, partes[2])
            if not os.path.isdir(d):
                return self.json_({"error": "no existe el caso"}, 404)
            if partes[3] == "analizar":
                m = json.load(open(os.path.join(d, "caso.json")))
                E = os.path.join(d, "entradas")
                if not os.path.isdir(os.path.join(E, "t1")):
                    return self.json_({"error": "falta el T1"}, 400)
                for i, _ in enumerate(m["corridas"]):
                    if not os.path.isdir(os.path.join(E, f"bold{i}")):
                        return self.json_({"error": f"falta el BOLD de la corrida {i + 1}"}, 400)
                if os.path.isdir(os.path.join(E, "dwi")):
                    m["dwi"] = "entradas/dwi"
                if os.path.isdir(os.path.join(E, "lesion")):
                    m["lesion"] = "entradas/lesion"
                    if m.get("previa_revisada") and os.path.isfile(os.path.join(E, "lesion", "mascara_revisada.nii")):
                        m["origen_lesion"] = "previa_registrada_revisada"
                elif os.path.isdir(os.path.join(E, "flair")):   # sin lesión dibujada: borrador desde el FLAIR
                    m["lesion"], m["flair"] = "auto", "entradas/flair"
                if os.path.isdir(os.path.join(E, "bold_inverso")):
                    m["bold_inverso"] = "entradas/bold_inverso"
                for i, c in enumerate(m["corridas"]):
                    logs = sorted(glob.glob(os.path.join(E, f"physlog{i}", "**", "*.log"), recursive=True))
                    if logs:
                        c["physlog"] = os.path.relpath(logs[0], d)
                json.dump(m, open(os.path.join(d, "caso.json"), "w"), indent=1, ensure_ascii=False)
                encolar(partes[2])
                return self.json_({"ok": True})
            if partes[3] == "pacs":
                pc = self.server.config.get("pacs")
                if not pc:
                    return self.json_({"error": "PACS no configurado en el servidor"}, 400)
                r = subprocess.run(["storescu", "-aet", pc.get("aet", "SUITEFMRI"), "-aec", pc["aec"], "+sd", "+r",
                                    pc["host"], str(pc.get("puerto", 104)), os.path.join(d, "dicom")],
                                   capture_output=True, text=True, timeout=600)
                return self.json_({"ok": r.returncode == 0, "detalle": (r.stderr or r.stdout)[-400:]},
                                  200 if r.returncode == 0 else 502)
        return self.json_({"error": "no existe"}, 404)


def main():
    cfg = cargar_config()
    ap = argparse.ArgumentParser()
    ap.add_argument("--puerto", type=int, default=cfg.get("puerto", 8790))
    ap.add_argument("--escuchar", default=cfg.get("escuchar", "0.0.0.0"))
    a = ap.parse_args()
    os.makedirs(CASOS, exist_ok=True)
    threading.Thread(target=trabajador, daemon=True).start()
    srv = http.server.ThreadingHTTPServer((a.escuchar, a.puerto), Manejador)
    srv.config = cfg
    print(f"Elocuente: servidor de análisis escuchando en {a.escuchar}:{a.puerto}\n  clave: {cfg['clave']}  (en {CONFIG})\n"
          f"  consola local: http://localhost:{a.puerto}/app/index.html", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

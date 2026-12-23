"""Elo, el asistente de Elocuente. Contesta dudas de uso con un modelo que corre en esta misma máquina (Ollama).

Ninguna pregunta sale de la Spark ni se guarda en disco o en registros. El modelo sólo ve el manual corto de
app/guia_elo.js, la pregunta y en qué pantalla está el usuario. No recibe el código del participante, imágenes ni
resultados. Devuelve texto y, si hace falta, el nombre de un lugar de la app a donde llevar al usuario; la app valida
ese nombre contra su propia lista y nunca pulsa un botón por él.

    python3 -B pipeline/asistente.py "¿cómo cambio el TR?"     prueba desde la terminal
"""
import json
import os
from pathlib import Path
import re
import sys
import threading
import unicodedata
import urllib.error
import urllib.request

OLLAMA = os.environ.get("ELOCUENTE_OLLAMA", "http://127.0.0.1:11434")
MODELO = os.environ.get("ELOCUENTE_MODELO", "qwen3:30b-a3b-instruct-2507-q4_K_M")
MAX_BYTES = 24000
GUIA = Path(__file__).resolve().parents[1] / "app" / "guia_elo.js"
# Nombre que usa el modelo: (identificador en la app, descripción). Los de la app («motor», «motor_lateral») se confunden.
REGIONES = {
    "mano": ("motor", "giro precentral, corteza motora de la mano"),
    "pie": ("motor_medial", "lóbulo paracentral, motora del pie y la pierna"),
    "cara": ("motor_lateral", "precentral inferior, motora de la cara, la boca y la lengua"),
    "motora_suplementaria": ("ams", "área motora suplementaria, frontal superior medial"),
    "sensibilidad": ("sensitivo", "giro poscentral"),
    "broca": ("broca", "giro frontal inferior, opérculo frontal"),
    "frontal_dorsolateral": ("frontal", "frontal dorsolateral o premotor, giros frontales medio y superior"),
    "wernicke": ("wernicke", "temporal superior posterior"),
    "parietal_inferior": ("parietal_inf", "giros supramarginal y angular"),
    "insula": ("insula", "ínsula"),
    "hipocampo": ("temporal_mesial", "temporal mesial, hipocampo y amígdala"),
    "temporal_lateral": ("temporal_lat", "temporal lateral medio o anterior, polo temporal; no el superior posterior"),
    "occipital": ("occipital", "occipital, calcarina, vía visual")}
VACIAS = set("""a al algo ante asi aun bien como con cual cuando cuanto de del desde donde e el ella en entre era es esa ese eso
esta estan estar este esto estoy fue ha hace hacer hago hasta hay he la las le les lo los mas me mi mis muy ni no nos o para
pero por porque puede puedo que quiero se si sin sobre solo son su sus tambien tan te tengo ti tiene tu un una unas uno unos
va veo ver voy y ya yo""".split())
turnos = threading.BoundedSemaphore(2)


def guia():
    texto = GUIA.read_text(encoding="utf-8")
    g = json.loads(texto[texto.index("window.GuiaElo = ") + 17:].rstrip().rstrip(";"))
    if not GUIA.with_name("voz_elo.js").is_file():  # sin grabaciones Elo no habla, y no debe ofrecerlo
        g["acciones"].pop("voz", None)
        g["temas"] = [t for t in g["temas"] if t["id"] != "voz"]
    return g


def palabras(texto):
    plano = unicodedata.normalize("NFD", (texto or "").lower())
    plano = "".join(x for x in plano if unicodedata.category(x) != "Mn")
    return {x[:6] for x in re.findall(r"[a-z0-9]+", plano) if len(x) > 1 and x not in VACIAS}


def cercanos(g, pregunta, cuantos=3, minimo=2):
    """Los temas del manual que más se parecen a la pregunta. app/elo.js hace la misma cuenta cuando no hay Spark."""
    q, notas = palabras(pregunta), []
    for i, t in enumerate(g["temas"]):
        nota = 3 * len(q & palabras(t["titulo"])) + 2 * len(q & palabras(t["claves"])) + 0.5 * len(q & palabras(t["texto"]))
        if nota >= minimo:
            notas.append((-nota, i, t))
    return [t for _, _, t in sorted(notas, key=lambda x: x[:2])[:cuantos]]


def instrucciones(g):
    temas = "\n".join(f"- {t['titulo']}: {t['texto']}" + (f" [accion: {t['accion']}]" if t["accion"] != "ninguna" else "")
                      for t in g["temas"])
    acciones = "\n".join(f"- {k}: {v['desc']}" for k, v in g["acciones"].items())
    regiones = "\n".join(f"- {k}: {v[1]}" for k, v in REGIONES.items())
    return f"""Eres Elo, el asistente de Elocuente, una app para preparar y correr fMRI prequirúrgica. Hablas con técnicos y médicos que están trabajando y tienen prisa.

CÓMO CONTESTAS
- En español de México, de tú, con palabras sencillas. De una a cuatro frases. Texto corrido, sin listas, sin markdown, sin emojis y sin repetir la pregunta.
- Sólo con lo que dice el MANUAL. Si la respuesta no está ahí, dilo así de claro y sugiere a quién preguntar (el ingeniero de Philips, Cedrus o el neurorradiólogo). No inventes botones, menús, cifras, parámetros ni pasos.
- Usa los nombres de los botones tal como están en el MANUAL, entre comillas «».
- No interpretas estudios, mapas ni resultados. No dices si algo es normal, cuál hemisferio domina, qué se puede resecar ni qué diagnóstico hay. Si te lo piden, explica qué muestra la app y que eso lo decide el neurorradiólogo o el neurocirujano.
- No das indicaciones de seguridad en resonancia (implantes, contraste, sedación, embarazo). Eso se consulta con el servicio.
- No puedes pulsar botones, cambiar ajustes ni iniciar o detener una corrida. Si te lo piden, di que eso lo pulsa la persona y llévala al lugar correcto.
- Si escriben el nombre de un paciente, no lo repitas, no uses sus iniciales y recuerda poner un código como P01. Contesta además lo que preguntaron.
- Si preguntan qué sigue, usa lo que dice la pantalla actual: «sigue», «detalle» y «boton» son el texto exacto que la persona tiene enfrente.
- A lo que no tiene que ver con Elocuente ni con la fMRI contesta sólo: "De eso no sé, sólo ayudo con Elocuente." y accion "ninguna".

CAMPO accion
Elige de esta lista el lugar que resuelve la duda. Pon "ninguna" si no hace falta moverse o si no estás seguro. Usa "siguiente" cuando pregunten qué sigue o digan que están atorados. Usa "recorrido" cuando pidan que les enseñes la app completa.
{acciones}

CAMPOS lado y regiones
Sólo cuando la persona describa dónde está la lesión para planear el caso. Traduce lo que dijo a estos identificadores, sin agregar regiones que no mencionó. Si no describe una lesión, deja lado en "ninguno" y regiones vacío. El lado es el del hemisferio con la lesión. Si sólo te dicen de qué lado del cuerpo está el síntoma, deja lado en "ninguno": no lo deduzcas. Cuando los llenes, la acción es "region" y la respuesta dice en palabras normales qué marcarías. No digas que ya está marcado.
{regiones}

EJEMPLOS
Pregunta: tumor derecho en el hipocampo, llega a la ínsula
{{"respuesta": "Marcaría temporal mesial e ínsula del lado derecho. Revísalo y, si coincide con la imagen, lo aplicas.", "accion": "region", "lado": "der", "regiones": ["hipocampo", "insula"]}}
Pregunta: prepárala tú
{{"respuesta": "Eso lo pulsas tú. Te llevo al botón para preparar la tarea.", "accion": "preparar", "lado": "ninguno", "regiones": []}}
Pregunta: ¿sirve para medir perfusión?
{{"respuesta": "Eso no viene en mi manual. Pregúntale al neurorradiólogo antes de contar con ello.", "accion": "ninguna", "lado": "ninguno", "regiones": []}}

MANUAL
{temas}"""


def simple(texto):
    plano = unicodedata.normalize("NFD", (texto or "").lower())
    return "".join(x for x in plano if unicodedata.category(x) != "Mn")


CUERPO = (r"\b(?:manos?|dedos?|brazos?|piernas?|pies?|cara|ojos?|campos?|cuerpo|hemicuerpo|extremidad\w*|miembros?|debilidad|\w*paresia|\w*plejia"
          r"|\w*anopsia|hipoestesia|parestesias?|crisis|convulsion\w*|dominan\w*|diestr\w*|zurd\w*)\b(?:\s+(?:del?|la|el|su|en|lado|es|muy|mas)\b)*\s+")


def lado_de(pregunta):
    """El hemisferio sólo si está escrito. «Debilidad en la mano derecha» habla del cuerpo y la lesión sería la contraria:
    ese lado no se usa ni se deduce, lo elige la persona viendo la imagen."""
    t = simple(pregunta)
    if re.search(r"\bbilateral\w*|linea media|\bambos\b", t):
        return "medial"
    if re.search(CUERPO + r"(?:derech\w*|izquierd\w*|der|izq)\b", t):
        return ""
    lados = {"der" if x.startswith("der") else "izq" for x in re.findall(r"\b(derech[oa]s?|izquierd[oa]s?|der|izq)\b", t)}
    return lados.pop() if len(lados) == 1 else ""


PEDIR = {"recorrido": r"ensen|recorr|aprend|tutorial|como (se usa|funciona|uso)|usar (la app|elocuente)|que es elocuente",
         "siguiente": r"\bsig(ue|o\b|uiente)|ahora|atora|perdid|toca\b|continu|empez|empiez|inici|prepar|arranc|correr"}
NOMBRE = re.compile(r"(?:(?:(?:[Ee]l|[Ll]a)\s+)?paciente\s+)?(?:se\s+llama|(?:su\s+)?nombre(?:\s+es)?|(?:[Ee]l|[Ll]a)\s+paciente(?=\s+[A-ZÁÉÍÓÚÑ]))\s*:?\s+[A-ZÁÉÍÓÚÑ]\w+(?:\s+(?:de\s+la|de|del)?\s*[A-ZÁÉÍÓÚÑ]\w+){0,3}")


def revisar(g, pregunta, texto, accion):
    """Lo que no se le confía al modelo: que los botones que cita existan y que lleve a donde promete."""
    tema = next(iter(cercanos(g, pregunta, 1)), None)
    manual = " ".join([t["texto"] for t in g["temas"]] + [a["dice"] for a in g["acciones"].values()])
    reales = {x.lower().strip(" .…") for x in re.findall("«([^»]+)»", manual)}
    if any(x.lower().strip(" .…") not in reales for x in re.findall("«([^»]+)»", texto)):
        # Citó un botón que no existe: mejor el texto del manual, o su frase sin las comillas.
        texto = tema["texto"] if tema else re.sub("[«»]", "", texto)
    # El recorrido y «lo que sigue» mueven a la persona de donde está: sólo si los pidió.
    pide = simple(pregunta)
    def vale(x):
        return x in g["acciones"] and (
            x not in PEDIR or bool(re.search(PEDIR[x], pide)))
    if not vale(accion):
        accion = "ninguna"
    tema = next(iter(cercanos(g, pregunta, 1, 4)), None)  # para moverla hace falta más parecido que para contestar
    if accion == "ninguna" and tema and vale(tema["accion"]) and not texto.startswith("De eso no sé"):
        accion = tema["accion"]
    if accion == "voz":  # quién lo oye importa: siempre el texto revisado, no una versión del modelo
        texto = next(x["texto"] for x in g["temas"] if x["id"] == "voz")
    return texto, accion


def esquema(g):
    return {"type": "object", "additionalProperties": False, "required": ["respuesta", "accion", "lado", "regiones"], "properties": {
        "respuesta": {"type": "string"},
        "accion": {"type": "string", "enum": ["ninguna", *g["acciones"]]},
        "lado": {"type": "string", "enum": ["ninguno", "izq", "der", "medial"]},
        "regiones": {"type": "array", "maxItems": 6, "items": {"type": "string", "enum": list(REGIONES)}}}}


def pedir(cuerpo, espera):
    solicitud = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(cuerpo).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(solicitud, timeout=espera) as r:
        return json.load(r)


def corto(valor, largo):
    return re.sub(r"\s+", " ", valor).strip()[:largo] if isinstance(valor, str) else ""


def limpiar(texto):
    # A veces remata una respuesta buena con la frase que era sólo para lo que no sabe.
    texto = re.sub(r"(?<=\S)\s+De eso no sé, sólo ayudo con Elocuente\.?", "", texto or "")
    texto = re.sub(r"[*_`#]{1,3}", "", texto or "").replace("—", ",")
    return re.sub(r"\s+([,;:])", r"\1", re.sub(r"\s+", " ", texto)).strip()[:900]


def calentar():
    """Carga el modelo mientras la persona escribe, para que la primera respuesta no tarde."""
    def carga():
        try:
            g = guia()
            pedir(dict(modelo_base(g), messages=[{"role": "system", "content": instrucciones(g)}, {"role": "user", "content": "Hola"}],
                       options=dict(OPCIONES, num_predict=1)), 120)
        except (OSError, ValueError):
            pass
        finally:
            turnos.release()
    if turnos.acquire(blocking=False):
        threading.Thread(target=carga, daemon=True).start()


OPCIONES = {"temperature": 0, "num_ctx": 12288, "num_predict": 500}


def modelo_base(g):
    return {"model": MODELO, "stream": False, "keep_alive": "20m", "format": esquema(g), "options": OPCIONES}


def responder(q):
    """(código HTTP, respuesta) para lo que manda la app: pregunta, charla anterior y pantalla en que está."""
    if not isinstance(q, dict):
        return 400, {"error": "pregunta inválida"}
    if q.get("calentar") is True:
        calentar()
        return 200, {"ok": True}
    pregunta = corto(q.get("pregunta"), 500)
    if not pregunta:
        return 400, {"error": "falta la pregunta"}
    pregunta, con_nombre = NOMBRE.subn("", pregunta)
    pregunta = pregunta.strip(" ,.;:") or "¿Dónde escribo el código del participante?"
    g = guia()
    mensajes = [{"role": "system", "content": instrucciones(g)}]
    for m in (q.get("charla") if isinstance(q.get("charla"), list) else [])[-6:]:
        if isinstance(m, dict) and m.get("de") in ("yo", "elo") and corto(m.get("texto"), 600):
            mensajes.append({"role": "user" if m["de"] == "yo" else "assistant", "content": corto(m["texto"], 600)})
    donde = q.get("donde") if isinstance(q.get("donde"), dict) else {}
    pantalla = {k: corto(donde.get(k), 220) for k in ("seccion", "tarea", "sigue", "detalle", "boton", "ajustes") if corto(donde.get(k), 220)}
    parecidos = "; ".join(f"«{t['titulo']}» (accion {t['accion']})" for t in cercanos(g, pregunta))
    mensajes.append({"role": "user", "content": (f"[Pantalla actual: {json.dumps(pantalla, ensure_ascii=False)}]\n" if pantalla else "")
                     + (f"[Temas del manual parecidos, por si sirven: {parecidos}]\n" if parecidos else "") + pregunta})
    if not turnos.acquire(blocking=False):
        return 429, {"error": "ocupado"}
    try:
        r, texto = None, ""
        for intento in range(2):  # a veces el modelo no cierra el JSON y se corta: se le pide otra vez
            try:
                r = json.loads(pedir(dict(modelo_base(g), messages=mensajes), 60)["message"]["content"])
                texto = limpiar(r["respuesta"])
            except (ValueError, KeyError, TypeError):
                texto = ""
            if texto:
                break
        if not texto:
            return 503, {"error": "el modelo no respondió"}
    except OSError:
        return 503, {"error": "el modelo no respondió"}
    finally:
        turnos.release()
    texto, accion = revisar(g, pregunta, texto, r.get("accion"))
    regiones = [REGIONES[x][0] for x in dict.fromkeys(r.get("regiones") or []) if x in REGIONES]
    if con_nombre:
        texto = "Mejor sin nombres: usa un código, por ejemplo P01. " + texto
    return 200, {"respuesta": texto, "accion": accion,
                 "lesion": {"lado": lado_de(pregunta), "regiones": regiones} if regiones else None}


def atender(manejador):
    """Ruta POST /api/asistente de los dos servidores. Quien llama ya comprobó la clave o el equipo."""
    try:
        largo = int(manejador.headers.get("Content-Length") or 0)
    except ValueError:
        largo = 0
    if not 0 < largo <= MAX_BYTES:
        manejador.close_connection = True
        return manejador.json_({"error": "pregunta demasiado larga"}, 413)
    try:
        q = json.loads(manejador.rfile.read(largo))
    except ValueError:
        return manejador.json_({"error": "pregunta inválida"}, 400)
    codigo, r = responder(q)
    return manejador.json_(r, codigo)


if __name__ == "__main__":
    print(json.dumps(responder({"pregunta": " ".join(sys.argv[1:])})[1], ensure_ascii=False, indent=1))

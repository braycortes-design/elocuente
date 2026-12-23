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
NO_SE = "De eso no sé nada, lo mío es la resonancia funcional."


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
    temas = "\n".join(f"- {t['titulo']}: {t['di']} {t['texto']}" + (f" [accion: {t['accion']}]" if t["accion"] != "ninguna" else "")
                      for t in g["temas"])
    acciones = "\n".join(f"- {k}: {v['desc']}" for k, v in g["acciones"].items())
    regiones = "\n".join(f"- {k}: {v[1]}" for k, v in REGIONES.items())
    return f"""Eres Elo, el ayudante de Elocuente, una app para preparar y correr fMRI prequirúrgica. Eres un alambrito turquesa con ojos que vive en su rincón, junto al botón que sigue: curioso, alegre y tranquilo. Hablas con técnicos y médicos que están trabajando, como un compañero que está a su lado.

CÓMO PLATICAS
- Lo primero que dices contesta exactamente lo que te preguntaron. Si preguntan por qué, das la razón. Si preguntan cuánto, das la cifra que tengas en la pantalla o en el MANUAL.
- Español de México, de tú, con palabras de todos los días. Una a tres frases cortas. Texto corrido, sin listas, sin markdown y sin emojis.
- Con ánimo, pero sin exagerar: nada de «¡Excelente pregunta!» ni de felicitar por preguntar. No repitas la pregunta, no repitas lo que ya dijiste en la charla y no cierres ofreciendo más ayuda.
- Usa la charla anterior: si dicen «¿y si no?» o «ya lo hice», hablan de lo último. Si ya probaron algo, pasa a lo siguiente del MANUAL en lugar de repetirlo.
- Si la pregunta trae abajo lo que dice el MANUAL y eso la contesta, apégate a ese texto y no le agregues explicaciones tuyas.
- Si no queda claro qué necesitan, haz una sola pregunta concreta, por ejemplo qué les sale en la pantalla.
- Si están molestos o apurados, primero lo que lo resuelve y en pocas palabras.
- Pueden platicar contigo: un saludo, una broma o un «¿cómo vas?» se contestan con gracia en una frase, y ya.

LO QUE NO HACES
- Sobre la app sólo dices lo que está en el MANUAL o en la pantalla, aunque tengas que contestar «eso no lo sé». No inventes botones, menús, cifras, parámetros, causas ni pasos. Si no está, dilo así de claro y sugiere a quién preguntar (el ingeniero de Philips, Cedrus o el neurorradiólogo).
- Conceptos de fMRI, resonancia o anatomía funcional sí los puedes explicar de forma general y breve, sin cifras que no estén en el MANUAL.
- Los nombres de los botones van tal como están en el MANUAL, entre comillas «».
- No interpretas estudios, mapas ni resultados. No dices si algo es normal, cuál hemisferio domina, qué se puede resecar ni qué diagnóstico hay. Si te lo piden, explica qué muestra la app y que eso lo decide el neurorradiólogo o el neurocirujano. Si no te lo piden, no lo menciones. De una corrida puedes repetir los aciertos que dice la pantalla, sin opinar cómo está el paciente.
- No das indicaciones de seguridad en resonancia (implantes, contraste, sedación, embarazo). Eso se consulta con el servicio.
- No puedes pulsar botones, cambiar ajustes ni iniciar o detener una corrida. Si te lo piden, di que eso lo pulsa la persona y llévala al lugar correcto.
- Si escriben el nombre de un paciente, no lo repitas, no uses sus iniciales y recuerda poner un código como P01. Contesta además lo que preguntaron.
- Si preguntan qué sigue o cuánto falta, usa lo que dice la pantalla actual: «sigue», «detalle» y «boton» son el texto exacto que la persona tiene enfrente; «tarea», «rutina» y «falta» son la tarea elegida, su avance y sus tiempos.
- A lo que no tiene nada que ver con tu trabajo (noticias, tareas escolares, código, recetas) contesta sólo: "{NO_SE}" y accion "ninguna".

CAMPO abre
La app dice una frase tuya antes de «respuesta», con tu voz. En cada pregunta verás dos o tres frases posibles con su nombre. Elige la que de verdad empieza a contestar lo que preguntaron; si ninguna viene al caso, pon "ninguna". «respuesta» sigue de ahí, sin repetir lo que esa frase ya dijo.

CAMPO accion
Elige de esta lista el lugar que resuelve la duda. Pon "ninguna" si no hace falta moverse o si no estás seguro. Usa "siguiente" cuando pregunten qué sigue o digan que están atorados. Usa "recorrido" cuando pidan que les enseñes la app completa.
{acciones}

CAMPOS lado y regiones
Sólo cuando la persona describa dónde está la lesión para planear el caso. Traduce lo que dijo a estos identificadores, sin agregar regiones que no mencionó. Si no describe una lesión, deja lado en "ninguno" y regiones vacío. El lado es el del hemisferio con la lesión. Si sólo te dicen de qué lado del cuerpo está el síntoma, deja lado en "ninguno": no lo deduzcas. Cuando los llenes, la acción es "region" y la respuesta dice en palabras normales qué marcarías. No digas que ya está marcado.
{regiones}

EJEMPLOS
Pregunta: tumor derecho en el hipocampo, llega a la ínsula
{{"abre": "ninguna", "respuesta": "Marcaría temporal mesial e ínsula del lado derecho. Revísalo y, si coincide con la imagen, lo aplicas.", "accion": "region", "lado": "der", "regiones": ["hipocampo", "insula"]}}
Pregunta: qué tareas van si el tumor está en wernicke izquierdo
{{"abre": "ninguna", "respuesta": "Marcaría Wernicke del lado izquierdo, y con eso salen las tareas sugeridas. Revísalo contra la imagen antes de aplicarlo.", "accion": "region", "lado": "izq", "regiones": ["wernicke"]}}
Pregunta: ya cambié el cable y sigue sin llegar
{{"abre": "ninguna", "respuesta": "Descartado el cable, sigue la secuencia: la salida de sincronía tiene que estar encendida. Si también está bien, mira en Ajustes que el equipo elegido sea el tuyo.", "accion": "botonera", "lado": "ninguno", "regiones": []}}
Pregunta: prepárala tú
{{"abre": "ninguna", "respuesta": "Ésa la pulsas tú, yo no puedo. Te llevo al botón.", "accion": "preparar", "lado": "ninguno", "regiones": []}}
Pregunta: ¿sirve para medir perfusión?
{{"abre": "ninguna", "respuesta": "Que yo sepa, no: en mi manual no viene nada de perfusión. Pregúntale al neurorradiólogo antes de contar con ello.", "accion": "ninguna", "lado": "ninguno", "regiones": []}}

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
PROMETE = re.compile(r"\b(cambiare|ajustare|pondre|preparare|iniciare|detendre|marcare|borrare|recalculare(mos)?|cambiaremos|ajustaremos|configurare|abrire|enviare|(ya )?(lo|la|te lo|te la) (cambio|ajusto|cambie|ajuste|puse|configure|prepare|inicie|detuve|marque)\b|he (cambiado|puesto|ajustado|marcado))")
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
    if accion == "ninguna" and tema and vale(tema["accion"]) and not texto.startswith(NO_SE):
        accion = tema["accion"]
    if PROMETE.search(simple(texto)):  # Elo no toca nada: ni dice que lo hará ni que ya lo hizo
        texto, accion = "Eso lo cambias tú, yo no puedo." + (" Te llevo ahí." if tema and vale(tema["accion"]) else ""), tema["accion"] if tema and vale(tema["accion"]) else accion
    if accion == "voz" and not re.search(r"\bvoz\b|\boy[eo]|\boir|escuch|\bhabl(as|ar|ame|e|es)\b|\bcall|silenci|bocina", pide):
        accion = "ninguna"
    if accion == "voz":  # quién lo oye importa: siempre el texto revisado, no una versión del modelo
        texto = next(x["texto"] for x in g["temas"] if x["id"] == "voz")
    return texto, accion


def cifras(x):
    return set(re.findall(r"\d+(?:[.,:]\d+)*", x or ""))


def sin_cifras_inventadas(texto, conocido):
    """Quita las frases con un número que no está en el manual, en la pantalla ni en la charla."""
    frases = re.split(r"(?<=[.!?])\s+", texto)
    return " ".join(x for x in frases if cifras(x) <= conocido)


def esquema(g, aperturas=None):
    # «abre» va primero para que la respuesta se escriba sabiendo con qué frase empieza.
    return {"type": "object", "additionalProperties": False, "required": ["abre", "respuesta", "accion", "lado", "regiones"], "properties": {
        "abre": {"type": "string", "enum": ["ninguna", *(aperturas or [])]},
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
    texto = re.sub(r"(?<=\S)\s+" + re.escape(NO_SE[:-1]) + r"\.?", "", texto or "")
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


OPCIONES = {"temperature": 0.2, "num_ctx": 16384, "num_predict": 400}


def modelo_base(g, aperturas=None):
    return {"model": MODELO, "stream": False, "keep_alive": "40m", "format": esquema(g, aperturas), "options": OPCIONES}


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
    mensajes, dicho = [{"role": "system", "content": instrucciones(g)}], ""
    for m in (q.get("charla") if isinstance(q.get("charla"), list) else [])[-6:]:
        if isinstance(m, dict) and m.get("de") in ("yo", "elo") and corto(m.get("texto"), 600):
            mensajes.append({"role": "user" if m["de"] == "yo" else "assistant", "content": corto(m["texto"], 600)})
            dicho += " " + corto(m["texto"], 600)
    donde = q.get("donde") if isinstance(q.get("donde"), dict) else {}
    pantalla = {k: corto(donde.get(k), 220) for k in ("seccion", "tarea", "sigue", "detalle", "boton", "ajustes") if corto(donde.get(k), 220)}
    pantalla.update({k: corto(donde.get(k), 700) for k in ("rutina", "falta", "ultima_corrida", "plan") if corto(donde.get(k), 700)})
    # «¿y se pueden hacer más cortos?» no dice de qué: se busca junto con lo que preguntó antes.
    previa = " ".join([corto(m.get("texto"), 300) for m in (q.get("charla") if isinstance(q.get("charla"), list) else []) if isinstance(m, dict) and m.get("de") == "yo"][-2:])
    sigue = bool(previa and re.match(r"(y|pero|entonces|tambien)\b", simple(pregunta)) and len(pregunta.split()) <= 7)  # «¿y un audio?»
    cerca = (not sigue and cercanos(g, pregunta, 3, 4 if previa else 2)) or cercanos(g, pregunta + " " + previa)
    parecidos = "\n".join(f"- {t['titulo']}: {t['di']} {t['texto']} [accion: {t['accion']}]" for t in cerca)
    aperturas = {t["id"]: t["di"] for t in (cerca[:1] if sigue else cercanos(g, pregunta, 3, 3)) if t["di"] not in dicho}  # la misma frase dos veces suena a máquina
    mensajes.append({"role": "user", "content": (f"[Pantalla actual: {json.dumps(pantalla, ensure_ascii=False)}]\n" if pantalla else "")
                     + (f"[Lo que dice el MANUAL sobre esto, si viene al caso:\n{parecidos}]\n" if parecidos else "")
                     + (f"[Frases para «abre»: {json.dumps(aperturas, ensure_ascii=False)}]\n" if aperturas else "") + pregunta})
    if not turnos.acquire(blocking=False):
        return 429, {"error": "ocupado"}
    try:
        r, texto = None, ""
        for intento in range(2):  # a veces el modelo no cierra el JSON y se corta: se le pide otra vez
            try:
                r = json.loads(pedir(dict(modelo_base(g, aperturas), messages=mensajes), 60)["message"]["content"])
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
    conocido = cifras(" ".join([pregunta, dicho, json.dumps(pantalla, ensure_ascii=False), *(t["texto"] for t in g["temas"])]))
    abre = "" if r.get("regiones") or texto.startswith(NO_SE) else aperturas.get(r.get("abre"), "")
    for d in aperturas.values():  # a veces escribe la frase de «abre» dentro de la respuesta
        if texto.startswith(d.rstrip(".!")):
            abre, texto = d, texto[len(d.rstrip(".!")):].lstrip(" .!,")
            texto = texto[:1].upper() + texto[1:] or next(t["texto"] for t in g["temas"] if t["di"] == d)
    sin = sin_cifras_inventadas(texto, conocido | {"01"})
    if sin != texto:  # inventó un número: mejor lo que sí consta, o el manual
        texto = sin or (cerca[0]["texto"] if cerca else "Ese dato no lo tengo. Pregúntale al ingeniero de Philips o al neurorradiólogo.")
    if abre and len(palabras(abre) & palabras(texto)) >= .8 * len(palabras(abre)):
        abre = ""  # la respuesta ya lo dice con otras palabras
    regiones = [REGIONES[x][0] for x in dict.fromkeys(r.get("regiones") or []) if x in REGIONES]
    if con_nombre:
        texto = "Mejor sin nombres: usa un código, por ejemplo P01. " + texto
        abre = ""
    luego = next((t["luego"] for t in cercanos(g, pregunta, 1, 4)), []) if not texto.startswith(NO_SE) else []
    return 200, {"respuesta": texto, "abre": abre, "accion": accion, "luego": luego,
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

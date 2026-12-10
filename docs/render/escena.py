"""Renders del README en Blender (Cycles) con las mallas de mallas.py.

Datos públicos: OpenNeuro ds000114, sujeto 07 (CC0). Corteza = isosuperficie del T1; color de la corteza =
mapa t de la tarea muestreado bajo cada vértice; fibras = tractografía CSD real del mismo sujeto.

blender -b --factory-startup -P escena.py -- MALLAS SALIDA TOMA [ancho alto muestras]
"""
import bpy, sys, json, math, mathutils
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:]
M, OUT, TOMA = argv[0], argv[1], argv[2]
W, H, SPP = (int(argv[3]), int(argv[4]), int(argv[5])) if len(argv) > 5 else (2000, 1000, 256)
S = 0.01
_c = json.load(open(f"{M}/centro.json"))
UMBRAL = _c.get("umbral", 3.35)
RANGO = 5.0      # unidades de t sobre el umbral en las que el color llega a pleno
cen = mathutils.Vector(_c["centro_mm"]) * S

for o in list(bpy.data.objects): bpy.data.objects.remove(o)
sc = bpy.context.scene
sc.render.engine = "CYCLES"; sc.cycles.device = "CPU"
try:   # GPU (CUDA) si existe; si no, CPU
    pr = bpy.context.preferences.addons["cycles"].preferences; pr.compute_device_type = "CUDA"; pr.refresh_devices()
    for d in pr.devices: d.use = d.type == "CUDA"
    if any(d.use for d in pr.devices): sc.cycles.device = "GPU"
except Exception: pass
sc.render.use_persistent_data = True; sc.cycles.samples = SPP; sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y = W, H
sc.view_settings.view_transform = "AgX"
try: sc.view_settings.look = "AgX - Punchy"
except TypeError: pass
sc.cycles.max_bounces = 8; sc.cycles.transparent_max_bounces = 64

def lin(h):
    h = h.lstrip("#"); c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [((x + 0.055) / 1.055) ** 2.4 if x > 0.04045 else x / 12.92 for x in c]

# fondo: casi negro azulado, un poco más claro arriba (degradado vertical por la dirección de la vista)
w = bpy.data.worlds.new("fondo"); sc.world = w; N = w.node_tree.nodes; L = w.node_tree.links
bg = next(n for n in N if n.type == "BACKGROUND")
tc = N.new("ShaderNodeTexCoord"); sep = N.new("ShaderNodeSeparateXYZ"); rp = N.new("ShaderNodeValToRGB")
L.new(tc.outputs["Window"], sep.inputs[0]); L.new(sep.outputs["Y"], rp.inputs[0])
rp.color_ramp.elements[0].color = lin("#040608") + [1]; rp.color_ramp.elements[1].color = lin("#0c1418") + [1]
L.new(rp.outputs[0], bg.inputs[0]); bg.inputs[1].default_value = 1.0

def nodos(nombre):
    m = bpy.data.materials.new(nombre); nt = m.node_tree
    p = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"); out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    return m, nt.nodes, nt.links, p, out

def rampa(N, L, entrada, colores, minimo=UMBRAL, maximo=10.0):
    mr = N.new("ShaderNodeMapRange"); mr.inputs["From Min"].default_value = minimo; mr.inputs["From Max"].default_value = maximo
    L.new(entrada, mr.inputs["Value"]); cr = N.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].color = lin(colores[0]) + [1]; cr.color_ramp.elements[1].color = lin(colores[1]) + [1]
    L.new(mr.outputs["Result"], cr.inputs[0]); return cr.outputs[0], mr.outputs["Result"]

def atributo(N, nombre):
    a = N.new("ShaderNodeAttribute"); a.attribute_type = "GEOMETRY"; a.attribute_name = nombre; return a.outputs["Fac"]

def mascara(N, L, valor):
    """Umbral transparente (Allen 2012): 0 bajo el umbral, sube hasta 1 cinco unidades de t arriba."""
    g = N.new("ShaderNodeMapRange"); g.inputs["From Min"].default_value = UMBRAL; g.inputs["From Max"].default_value = UMBRAL + RANGO
    g.interpolation_type = "SMOOTHSTEP"; L.new(valor, g.inputs["Value"])
    pw = N.new("ShaderNodeMath"); pw.operation = "POWER"; pw.inputs[1].default_value = 1.5; L.new(g.outputs["Result"], pw.inputs[0])
    return pw.outputs[0]

MAPAS = {   # mapa: (color bajo, color alto)
    "verbos": ("#b8560f", "#ffc35a"),
    "dedos": ("#1f8f9a", "#7ff0e6"),
    "pie": ("#2a6fc9", "#9cc8ff"),
    "labios": ("#7c4fd6", "#cdb3ff"),
    "motor": ("#1f8f9a", "#7ff0e6"),      # redes de reposo
    "lenguaje": ("#b8560f", "#ffc35a"),
}

def corteza_vidrio(mapas, borde=0.5, ventana=None):
    """Corteza como vidrio ahumado: opaca de canto, transparente de frente; los mapas se encienden encima."""
    m, N, L, p, out = nodos("corteza_vidrio")
    p.inputs["Base Color"].default_value = lin("#20343b") + [1]; p.inputs["Roughness"].default_value = 0.32
    p.inputs["Specular IOR Level"].default_value = 0.6
    p.inputs["Coat Weight"].default_value = 0.4
    lw = N.new("ShaderNodeLayerWeight"); lw.inputs["Blend"].default_value = borde
    cr = N.new("ShaderNodeMapRange"); cr.inputs["To Min"].default_value = 0.015; cr.inputs["To Max"].default_value = 0.9
    L.new(lw.outputs["Facing"], cr.inputs["Value"])
    tr = N.new("ShaderNodeBsdfTransparent"); mx = N.new("ShaderNodeMixShader")
    L.new(cr.outputs["Result"], mx.inputs["Fac"]); L.new(tr.outputs[0], mx.inputs[1]); L.new(p.outputs[0], mx.inputs[2])
    ultimo = mx.outputs[0]
    for k in mapas:
        v = atributo(N, k); col, fuerza = rampa(N, L, v, MAPAS[k])
        em = N.new("ShaderNodeEmission"); L.new(col, em.inputs["Color"])
        st = N.new("ShaderNodeMath"); st.operation = "MULTIPLY_ADD"; st.inputs[1].default_value = 5.0; st.inputs[2].default_value = 1.5
        L.new(fuerza, st.inputs[0]); L.new(st.outputs[0], em.inputs["Strength"])
        mk = N.new("ShaderNodeMath"); mk.operation = "MULTIPLY"; mk.inputs[1].default_value = 0.85
        L.new(mascara(N, L, v), mk.inputs[0])
        m2 = N.new("ShaderNodeMixShader"); L.new(mk.outputs[0], m2.inputs["Fac"]); L.new(ultimo, m2.inputs[1]); L.new(em.outputs[0], m2.inputs[2])
        ultimo = m2.outputs[0]
    # la cara de atrás casi no se ve: sin esto el vidrio se ve doble y turbio
    geo = N.new("ShaderNodeNewGeometry"); bf = N.new("ShaderNodeMath"); bf.operation = "MULTIPLY"; bf.inputs[1].default_value = 0.8
    L.new(geo.outputs["Backfacing"], bf.inputs[0]); tr2 = N.new("ShaderNodeBsdfTransparent"); m3 = N.new("ShaderNodeMixShader")
    L.new(bf.outputs[0], m3.inputs["Fac"]); L.new(ultimo, m3.inputs[1]); L.new(tr2.outputs[0], m3.inputs[2])
    final = m3.outputs[0]
    if ventana:   # craneotomía: una ventana redonda en la corteza deja ver la lesión
        geo2 = N.new("ShaderNodeNewGeometry"); dv = N.new("ShaderNodeVectorMath"); dv.operation = "DISTANCE"
        dv.inputs[1].default_value = ventana[0]; L.new(geo2.outputs["Position"], dv.inputs[0])
        bd = N.new("ShaderNodeMapRange"); bd.inputs["From Min"].default_value = ventana[1] * 0.92; bd.inputs["From Max"].default_value = ventana[1]
        bd.inputs["To Min"].default_value = 1.0; bd.inputs["To Max"].default_value = 0.0; L.new(dv.outputs["Value"], bd.inputs["Value"])
        tr3 = N.new("ShaderNodeBsdfTransparent"); m4 = N.new("ShaderNodeMixShader")
        L.new(bd.outputs["Result"], m4.inputs["Fac"]); L.new(final, m4.inputs[1]); L.new(tr3.outputs[0], m4.inputs[2]); final = m4.outputs[0]
        # borde de la ventana encendido, fino
        rim = N.new("ShaderNodeMapRange"); rim.inputs["From Min"].default_value = ventana[1] * 0.985; rim.inputs["From Max"].default_value = ventana[1] * 1.03
        rim.interpolation_type = "SMOOTHERSTEP"; L.new(dv.outputs["Value"], rim.inputs["Value"])
        pk = N.new("ShaderNodeMath"); pk.operation = "PINGPONG"; pk.inputs[1].default_value = 0.5; L.new(rim.outputs["Result"], pk.inputs[0])
        k2 = N.new("ShaderNodeMath"); k2.operation = "MULTIPLY"; k2.inputs[1].default_value = 2.0; L.new(pk.outputs[0], k2.inputs[0])
        em2 = N.new("ShaderNodeEmission"); em2.inputs["Color"].default_value = lin("#e9f6f7") + [1]; em2.inputs["Strength"].default_value = 3
        m5 = N.new("ShaderNodeMixShader"); L.new(k2.outputs[0], m5.inputs["Fac"]); L.new(final, m5.inputs[1]); L.new(em2.outputs[0], m5.inputs[2]); final = m5.outputs[0]
    L.new(final, out.inputs["Surface"]); return m

def corteza_opaca(mapas):
    """Corteza mate color pizarra; cada mapa colorea la superficie con su rampa y un brillo leve."""
    m, N, L, p, out = nodos("corteza_opaca")
    base = N.new("ShaderNodeRGB"); base.outputs[0].default_value = lin("#55646b") + [1]
    ao = N.new("ShaderNodeAmbientOcclusion"); ao.inputs["Distance"].default_value = 0.06; ao.samples = 16
    oscuro = N.new("ShaderNodeMix"); oscuro.data_type = "RGBA"; oscuro.blend_type = "MULTIPLY"
    L.new(ao.outputs["AO"], oscuro.inputs["Factor"]); oscuro.inputs["A"].default_value = (1, 1, 1, 1)
    L.new(base.outputs[0], oscuro.inputs["A"]); L.new(base.outputs[0], oscuro.inputs["B"])
    color = oscuro.outputs["Result"]; brillo = None
    for k in mapas:
        v = atributo(N, k); col, fuerza = rampa(N, L, v, MAPAS[k]); mk = mascara(N, L, v)
        mx = N.new("ShaderNodeMix"); mx.data_type = "RGBA"; L.new(mk, mx.inputs["Factor"]); L.new(color, mx.inputs["A"]); L.new(col, mx.inputs["B"])
        color = mx.outputs["Result"]
        b = N.new("ShaderNodeMath"); b.operation = "MULTIPLY"; L.new(mk, b.inputs[0]); L.new(fuerza, b.inputs[1])
        if brillo is None: brillo = b.outputs[0]
        else:
            s = N.new("ShaderNodeMath"); s.operation = "MAXIMUM"; L.new(brillo, s.inputs[0]); L.new(b.outputs[0], s.inputs[1]); brillo = s.outputs[0]
    L.new(color, p.inputs["Base Color"]); p.inputs["Roughness"].default_value = 0.62
    if brillo is not None:
        L.new(color, p.inputs["Emission Color"])
        e = N.new("ShaderNodeMath"); e.operation = "MULTIPLY_ADD"; e.inputs[1].default_value = 0.9; e.inputs[2].default_value = 0.0
        L.new(brillo, e.inputs[0]); L.new(e.outputs[0], p.inputs["Emission Strength"])
    L.new(p.outputs[0], out.inputs["Surface"]); return m

def corteza(mat, suave=0):
    bpy.ops.wm.ply_import(filepath=f"{M}/corteza.ply")
    o = bpy.context.selected_objects[0]; o.name = "corteza"
    me = o.data; vals = np.load(f"{M}/corteza_mapas.npz")
    assert len(me.vertices) == len(vals[vals.files[0]]), (len(me.vertices), len(vals[vals.files[0]]))
    for k in vals.files:
        a = me.attributes.new(k, "FLOAT", "POINT"); a.data.foreach_set("value", vals[k].astype(np.float32))
    me.shade_smooth(); me.materials.append(mat)
    if suave:   # el vidrio se lee mejor con la superficie alisada; conserva vértices y mapas
        md = o.modifiers.new("alisar", "LAPLACIANSMOOTH"); md.iterations = suave; md.lambda_factor = 0.6; md.use_volume_preserve = True
    o.scale = (S, S, S); o.location = -cen; return o

def fibras(paquetes, color=None, radio=0.0011, emision=2.0, mezcla_dir=0.0, max_por=900):
    """Fibras como curvas de pelo de Cycles. color=None: color por dirección (rojo I-D, verde A-P, azul S-I)."""
    F = json.load(open(f"{M}/fibras.json"))
    lineas = [np.array(l) for b in paquetes for l in F[b][:max_por]]
    pos = np.concatenate(lineas) * S - np.array(cen)
    tan = np.concatenate([np.gradient(l, axis=0) for l in lineas])
    tan = np.abs(tan) / (np.linalg.norm(tan, axis=1, keepdims=True) + 1e-9)
    if color is None: rgb = tan
    else: rgb = (1 - mezcla_dir) * np.array(lin(color)) + mezcla_dir * tan * np.array(lin(color)).max()
    rgb = np.clip(rgb, 0, 1)
    hc = bpy.data.hair_curves.new("fib_" + paquetes[0]); hc.add_curves([len(l) for l in lineas])
    hc.attributes["position"].data.foreach_set("vector", pos.astype(np.float32).ravel())
    r = hc.attributes.new("radius", "FLOAT", "POINT"); r.data.foreach_set("value", np.full(len(pos), radio, np.float32))
    c = hc.attributes.new("col", "FLOAT_COLOR", "POINT")
    c.data.foreach_set("color", np.c_[rgb, np.ones(len(rgb))].astype(np.float32).ravel())
    o = bpy.data.objects.new("fib_" + paquetes[0], hc); sc.collection.objects.link(o)
    m, N, L, p, out = nodos("m_fib_" + paquetes[0])
    a = N.new("ShaderNodeAttribute"); a.attribute_type = "GEOMETRY"; a.attribute_name = "col"
    L.new(a.outputs["Color"], p.inputs["Base Color"]); L.new(a.outputs["Color"], p.inputs["Emission Color"])
    p.inputs["Emission Strength"].default_value = emision; p.inputs["Roughness"].default_value = 0.3
    hc.materials.append(m); return o

def lesion(centro_mm, radio_mm, color="#e8453c"):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=5, radius=radio_mm * S, location=mathutils.Vector(centro_mm) * S - cen)
    o = bpy.context.active_object; o.name = "lesion"; o.data.shade_smooth()
    d = o.modifiers.new("relieve", "DISPLACE"); t = bpy.data.textures.new("nube", "CLOUDS"); t.noise_scale = 0.08; d.texture = t; d.strength = 0.012
    m, N, L, p, out = nodos("lesion"); p.inputs["Base Color"].default_value = lin(color) + [1]
    p.inputs["Roughness"].default_value = 0.3
    p.inputs["Emission Color"].default_value = lin(color) + [1]; p.inputs["Emission Strength"].default_value = 4.0
    o.data.materials.append(m); return o

def segmento(a_mm, b_mm, color="#f4f7f8", radio=0.0018, nombre="medida"):
    """Línea de medida entre dos puntos (los más cercanos entre lesión y estructura)."""
    hc = bpy.data.hair_curves.new(nombre); hc.add_curves([2])
    pos = np.array([a_mm, b_mm]) * S - np.array(cen)
    hc.attributes["position"].data.foreach_set("vector", pos.astype(np.float32).ravel())
    r = hc.attributes.new("radius", "FLOAT", "POINT"); r.data.foreach_set("value", np.full(2, radio, np.float32))
    o = bpy.data.objects.new(nombre, hc); sc.collection.objects.link(o)
    m, N, L, p, out = nodos("m_" + nombre); em = N.new("ShaderNodeEmission"); em.inputs["Color"].default_value = lin(color) + [1]
    em.inputs["Strength"].default_value = 6; L.new(em.outputs[0], out.inputs["Surface"]); hc.materials.append(m)
    for q in (a_mm, b_mm):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=radio * 2.2, location=mathutils.Vector(q) * S - cen)
        bpy.context.active_object.data.materials.append(m)
    return o

def zona(centro_mm, radio_mm, color, fuerza=1.5, nombre="zona"):
    """Margen de riesgo alrededor de la lesión: esfera de vidrio que sólo brilla en el canto."""
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radio_mm * S, location=mathutils.Vector(centro_mm) * S - cen, segments=96, ring_count=48)
    o = bpy.context.active_object; o.name = nombre; o.data.shade_smooth()
    m, N, L, p, out = nodos("m_" + nombre); lw = N.new("ShaderNodeLayerWeight"); lw.inputs["Blend"].default_value = 0.12
    em = N.new("ShaderNodeEmission"); em.inputs["Color"].default_value = lin(color) + [1]; em.inputs["Strength"].default_value = fuerza
    tr = N.new("ShaderNodeBsdfTransparent"); mx = N.new("ShaderNodeMixShader")
    pw = N.new("ShaderNodeMath"); pw.operation = "POWER"; pw.inputs[1].default_value = 2.0; L.new(lw.outputs["Facing"], pw.inputs[0])
    L.new(pw.outputs[0], mx.inputs["Fac"]); L.new(tr.outputs[0], mx.inputs[1]); L.new(em.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs["Surface"]); o.data.materials.append(m); return o

def nodos_esfera(puntos, color="#f0a23c", radio_mm=3.0):
    """Semillas de reposo: esferas ámbar encendidas (los nodos del logo)."""
    m, N, L, p, out = nodos("semilla"); p.inputs["Base Color"].default_value = lin(color) + [1]
    p.inputs["Emission Color"].default_value = lin(color) + [1]; p.inputs["Emission Strength"].default_value = 8
    for q in puntos:
        bpy.ops.mesh.primitive_uv_sphere_add(radius=radio_mm * S, location=mathutils.Vector(q) * S - cen, segments=48, ring_count=24)
        o = bpy.context.active_object; o.data.shade_smooth(); o.data.materials.append(m)

def luz(nombre, loc, energia, color, tam=2.0):
    l = bpy.data.lights.new(nombre, "AREA"); l.energy = energia; l.color = lin(color); l.size = tam
    o = bpy.data.objects.new(nombre, l); sc.collection.objects.link(o); o.location = loc
    o.rotation_euler = (-mathutils.Vector(loc)).to_track_quat("-Z", "Y").to_euler(); return o

def camara(loc, mira=(0, 0, 0), lente=50, foco=None, f=4.0, giro=0):
    c = bpy.data.cameras.new("cam"); c.lens = lente
    o = bpy.data.objects.new("cam", c); sc.collection.objects.link(o); o.location = loc
    q = (mathutils.Vector(mira) - mathutils.Vector(loc)).to_track_quat("-Z", "Y") @ mathutils.Quaternion((0, 0, 1), math.radians(giro))
    o.rotation_euler = q.to_euler(); sc.camera = o
    if foco:
        c.dof.use_dof = True; c.dof.focus_distance = (mathutils.Vector(loc) - mathutils.Vector(mira)).length * foco; c.dof.aperture_fstop = f

CIAN, TURQUESA = "#3d86ff", "#33dcc0"

if TOMA == "portada" or TOMA.startswith("giro"):        # vidrio ahumado, haces turquesa y lenguaje en ámbar: los colores de la marca
    corteza(corteza_vidrio(["verbos"]), suave=12)
    fibras(["CST_izq", "CST_der"], CIAN, mezcla_dir=0.2, radio=0.0008, max_por=320, emision=1.3)
    fibras(["AF_izq", "AF_der"], TURQUESA, mezcla_dir=0.2, radio=0.0008, max_por=600, emision=1.3)
    luz("clave", (-3.5, -1.5, 3.5), 1100, "#d8e8ff", 4); luz("contra", (3.0, 3.5, 2.0), 1400, "#ffd2a0", 3)
    luz("silueta", (2.5, -3.5, 1.0), 1600, "#9fe7f0", 3); luz("rasante", (-1.0, 3.5, -2.5), 250, "#7fd0d6", 5)
    camara((-4.6, 2.75, 1.3), (0.0, 0.05, 0.0), 78, foco=1.0, f=5.6)
elif TOMA == "tractos":      # convención de color por dirección; corteza apenas insinuada
    corteza(corteza_vidrio([], borde=0.75), suave=12)
    fibras(["CST_izq", "CST_der", "AF_izq", "AF_der"], None, radio=0.0010, emision=0.9)
    luz("clave", (-2, -3, 4), 900, "#e6f0ff", 4); luz("contra", (3, 2, 2), 600, "#ffe1c4", 3)
    camara((-0.25, -4.6, 3.3), (0, 0.1, 0.0), 62)
elif TOMA == "superficie":   # corteza opaca con los cuatro mapas de tarea, vista lateral izquierda
    corteza(corteza_opaca(["verbos", "labios", "pie", "dedos"]))
    luz("clave", (-3.5, 2.0, 3.5), 1400, "#f2f6ff", 4); luz("relleno", (-3.5, -3.0, 0.2), 450, "#a8c8d8", 5)
    luz("contra", (2.5, 0.0, 3.5), 900, "#ffd9b0", 3)
    camara((-5.2, 0.25, 0.45), (0, 0.02, 0.06), 70)
elif TOMA == "somatotopia":  # vista superior: pie medial, mano, labios lateral sobre el giro precentral
    corteza(corteza_opaca(["labios", "pie", "dedos"]))
    luz("clave", (-1.5, -1.0, 5), 2400, "#f2f6ff", 4); luz("relleno", (2.0, 2.5, 3), 500, "#a8c8d8", 5)
    luz("contra", (0, 4, 1), 700, "#ffd9b0", 3)
    camara((-1.5, 0.0, 5.2), (-0.2, 0.0, 0.2), 62, giro=0)
elif TOMA == "bisturi":      # lesión simulada junto al CST izquierdo y la mano; ver docs/render/LEEME.md
    cfg = json.load(open(f"{M}/bisturi.json"))
    mira = mathutils.Vector(cfg["centro_mm"]) * S - cen
    pos_cam = mira + mathutils.Vector((-3.3, 1.6, 1.9))
    hacia = (pos_cam - mira).normalized()
    corteza(corteza_vidrio(["dedos"], borde=0.6, ventana=(mira + hacia * 0.16, 0.24)), suave=12)
    lesion(cfg["centro_mm"], cfg["radio_mm"])
    zona(cfg["centro_mm"], cfg["radio_mm"] + 5, "#ff5a4a", 2.0, "zona5"); zona(cfg["centro_mm"], cfg["radio_mm"] + 10, "#f0a23c", 1.2, "zona10")
    fibras(["CST_izq"], CIAN, mezcla_dir=0.2, radio=0.0009, emision=1.3, max_por=500)
    luz("clave", (-3.5, -1.5, 3.5), 1100, "#d8e8ff", 4); luz("contra", (3.0, 3.0, 2.5), 1100, "#ffd2a0", 3)
    luz("silueta", (2.5, -3.5, 1.0), 1200, "#9fe7f0", 3)
    camara(tuple(pos_cam), tuple(mira + mathutils.Vector((0.3, -0.25, -0.3))), 60, foco=1.0, f=4.0)
elif TOMA == "reposo":       # redes de reposo por conectividad de semilla, con las semillas en ámbar
    cfg = json.load(open(f"{M}/reposo.json"))
    RANGO = 2.5
    corteza(corteza_vidrio(["motor", "lenguaje"], borde=0.55), suave=12)
    nodos_esfera([v for k, v in cfg["semillas_paciente_mm"].items()])
    luz("clave", (-3.5, -1.5, 3.5), 1100, "#d8e8ff", 4); luz("contra", (3.0, 3.5, 2.0), 1300, "#ffd2a0", 3)
    luz("silueta", (2.5, -3.5, 1.0), 1500, "#9fe7f0", 3)
    camara((-4.6, 1.2, 2.2), (0.0, 0.0, 0.0), 72)

if TOMA.startswith("giro"):   # vuelta completa de la portada para la animación del README
    TOMA_BASE, cuadros = "giro", int(TOMA[4:] or 96)
    eje = bpy.data.objects.new("eje", None); sc.collection.objects.link(eje)
    cam = sc.camera; cam.parent = eje
    sc.frame_start, sc.frame_end = 1, cuadros
    eje.rotation_euler = (0, 0, 0); eje.keyframe_insert("rotation_euler", index=2, frame=1)
    eje.rotation_euler = (0, 0, math.radians(360 * cuadros / (cuadros + 1))); eje.keyframe_insert("rotation_euler", index=2, frame=cuadros)
    for fc in (eje.animation_data.action.layers[0].strips[0].channelbags[0].fcurves if hasattr(eje.animation_data.action, "layers") else eje.animation_data.action.fcurves):
        for k in fc.keyframe_points: k.interpolation = "LINEAR"
    sc.render.film_transparent = True          # fondo transparente; el vidrio conserva el tono del mundo
    sc.render.filepath = f"{OUT}/giro/c_"; sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    bpy.ops.render.render(animation=True); print("@@JSON@@", json.dumps({"ok": True, "cuadros": cuadros})); raise SystemExit

bpy.context.view_layer.update()
sc.render.filepath = f"{OUT}/{TOMA}.png"; bpy.ops.render.render(write_still=True)
print("@@JSON@@", json.dumps({"ok": True, "png": sc.render.filepath}))

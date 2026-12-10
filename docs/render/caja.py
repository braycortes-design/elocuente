"""Render de producto de la caja de trigger (vista explotada), según caja_trigger/LEEME.md:
caja de aluminio, BNC hembra aislado, optoacoplador H11L1 en placa perforada, Raspberry Pi Pico, LED y botón de prueba.
Modelo ilustrativo hecho con primitivas; las medidas son aproximadas.

blender -b --factory-startup -P caja.py -- SALIDA.png [ancho alto muestras]
blender -b --factory-startup -P caja.py -- CARPETA ancho alto muestras video   (bucle de un TR: el pulso viaja
    del resonador por el BNC, cruza el H11L1, llega a la Pico, enciende el LED y sale por USB; cuadros f_####.png)
"""
import bpy, sys, math, mathutils, json
argv = sys.argv[sys.argv.index("--") + 1:]
OUT = argv[0]; W, H, SPP = (int(argv[1]), int(argv[2]), int(argv[3])) if len(argv) > 3 else (3840, 2160, 160)
VIDEO = len(argv) > 4 and argv[4] == "video"
RUTAS = {}   # puntos de control de cada cable, para que el pulso siga su recorrido
MM = 0.01   # 1 mm = 0.01 unidades

for o in list(bpy.data.objects): bpy.data.objects.remove(o)
sc = bpy.context.scene
sc.render.engine = "CYCLES"; sc.cycles.samples = SPP; sc.cycles.use_denoising = True; sc.cycles.device = "CPU"
try:
    pr = bpy.context.preferences.addons["cycles"].preferences; pr.compute_device_type = "CUDA"; pr.refresh_devices()
    for d in pr.devices: d.use = d.type == "CUDA"
    if any(d.use for d in pr.devices): sc.cycles.device = "GPU"
except Exception: pass
sc.render.resolution_x, sc.render.resolution_y = W, H
sc.view_settings.view_transform = "AgX"
try: sc.view_settings.look = "AgX - Punchy"
except TypeError: pass

def lin(h):
    h = h.lstrip("#"); c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [((x + 0.055) / 1.055) ** 2.4 if x > 0.04045 else x / 12.92 for x in c]

w = bpy.data.worlds.new("fondo"); sc.world = w
bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND"); bg.inputs[0].default_value = lin("#05080a") + [1]

def mat(nombre, color, metal=0.0, rug=0.4, emision=0.0, coat=0.0):
    m = bpy.data.materials.new(nombre); p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value = lin(color) + [1]; p.inputs["Metallic"].default_value = metal; p.inputs["Roughness"].default_value = rug
    p.inputs["Coat Weight"].default_value = coat
    if emision: p.inputs["Emission Color"].default_value = lin(color) + [1]; p.inputs["Emission Strength"].default_value = emision
    return m

ALU = mat("aluminio", "#2b3034", 1.0, 0.38); ALU_IN = mat("aluminio_int", "#6b737a", 1.0, 0.55)
NIQUEL = mat("niquel", "#c9cdd0", 1.0, 0.18); ORO = mat("oro", "#e3b04b", 1.0, 0.22)
PICO_PCB = mat("pico_pcb", "#1c6b3c", 0.0, 0.35, coat=0.6); NEGRO = mat("chip", "#141618", 0.0, 0.45)
BLANCO = mat("blanco", "#e9ecec", 0.0, 0.4); PLASTICO = mat("plastico", "#101214", 0.0, 0.35)
LED = mat("led", "#ff8a3d", 0.0, 0.1, emision=18.0); TEFLON = mat("aislante", "#e8e2d4", 0.0, 0.5)
CABLE = mat("cable", "#16191b", 0.0, 0.45)

def placa_perforada():
    m = bpy.data.materials.new("perforada"); N = m.node_tree.nodes; L = m.node_tree.links
    p = next(n for n in N if n.type == "BSDF_PRINCIPLED")
    tc = N.new("ShaderNodeTexCoord"); sc_ = N.new("ShaderNodeVectorMath"); sc_.operation = "SCALE"; sc_.inputs["Scale"].default_value = 1 / (2.54 * MM)
    L.new(tc.outputs["Object"], sc_.inputs[0]); fr = N.new("ShaderNodeVectorMath"); fr.operation = "FRACTION"; L.new(sc_.outputs[0], fr.inputs[0])
    sub = N.new("ShaderNodeVectorMath"); sub.operation = "SUBTRACT"; sub.inputs[1].default_value = (0.5, 0.5, 0.5); L.new(fr.outputs[0], sub.inputs[0])
    sep = N.new("ShaderNodeSeparateXYZ"); L.new(sub.outputs[0], sep.inputs[0])
    cmb = N.new("ShaderNodeCombineXYZ"); L.new(sep.outputs["X"], cmb.inputs["X"]); L.new(sep.outputs["Y"], cmb.inputs["Y"])
    ln = N.new("ShaderNodeVectorMath"); ln.operation = "LENGTH"; L.new(cmb.outputs[0], ln.inputs[0])
    cr = N.new("ShaderNodeValToRGB"); L.new(ln.outputs["Value"], cr.inputs[0])
    e = cr.color_ramp.elements; e[0].position = 0.13; e[0].color = lin("#0b0c0c") + [1]; e[1].position = 0.14; e[1].color = lin("#b87333") + [1]
    e2 = e.new(0.30); e2.color = lin("#b87333") + [1]; e3 = e.new(0.31); e3.color = lin("#6b4a24") + [1]
    L.new(cr.outputs[0], p.inputs["Base Color"])
    mt = N.new("ShaderNodeMath"); mt.operation = "LESS_THAN"; mt.inputs[1].default_value = 0.30; L.new(ln.outputs["Value"], mt.inputs[0])
    mt2 = N.new("ShaderNodeMath"); mt2.operation = "MULTIPLY"; mt2.inputs[1].default_value = 0.9; L.new(mt.outputs[0], mt2.inputs[0])
    L.new(mt2.outputs[0], p.inputs["Metallic"]); p.inputs["Roughness"].default_value = 0.45
    return m

def caja(nombre, dims_mm, loc_mm, material, bisel_mm=0.6, seg=3):
    bpy.ops.mesh.primitive_cube_add(size=1, location=mathutils.Vector(loc_mm) * MM)
    o = bpy.context.active_object; o.name = nombre; o.scale = mathutils.Vector(dims_mm) * MM
    bpy.ops.object.transform_apply(scale=True)
    if bisel_mm: b = o.modifiers.new("bisel", "BEVEL"); b.width = bisel_mm * MM; b.segments = seg; b.limit_method = "ANGLE"
    o.data.materials.append(material); o.data.shade_smooth_by_angle() if hasattr(o.data, "shade_smooth_by_angle") else None
    return o

def cilindro(nombre, r_mm, h_mm, loc_mm, material, rot=(0, 0, 0), v=64, bisel_mm=0.0):
    bpy.ops.mesh.primitive_cylinder_add(radius=r_mm * MM, depth=h_mm * MM, location=mathutils.Vector(loc_mm) * MM, rotation=rot, vertices=v)
    o = bpy.context.active_object; o.name = nombre; o.data.materials.append(material)
    if bisel_mm: b = o.modifiers.new("bisel", "BEVEL"); b.width = bisel_mm * MM; b.segments = 2; b.limit_method = "ANGLE"
    o.data.shade_smooth(); return o

def hueco(obj, cortador):
    md = obj.modifiers.new("hueco_" + cortador.name, "BOOLEAN"); md.object = cortador; md.operation = "DIFFERENCE"; md.solver = "EXACT"
    try: md.material_mode = "TRANSFER"
    except Exception: pass
    cortador.hide_render = True; cortador.hide_viewport = True

# ---------- caja (base abierta) : 100 × 60 × 32 mm, pared 2 mm ----------
LX, LY, LZ, P = 100, 60, 26, 2.0
base = caja("base", (LX, LY, LZ), (0, 0, LZ / 2), ALU, bisel_mm=2.4, seg=4)
interior = caja("int", (LX - 2 * P, LY - 2 * P, LZ), (0, 0, LZ / 2 + P), ALU_IN, bisel_mm=0); hueco(base, interior)
# tapa flotando arriba (vista explotada)
tapa = caja("tapa", (LX, LY, 3), (6, 22, LZ + 48), ALU, bisel_mm=1.2, seg=4); tapa.rotation_euler = (math.radians(-8), math.radians(4), 0)


# ---------- BNC hembra en la cara -X, con buje aislante ----------
rx = (0, math.radians(90), 0)
h_bnc = cilindro("h_bnc", 5.0, 10, (-LX / 2, 0, LZ / 2), NIQUEL, rx); hueco(base, h_bnc)
cilindro("aislante_bnc", 6.5, 1.6, (-LX / 2 - 0.9, 0, LZ / 2), TEFLON, rx, bisel_mm=0.3)
cilindro("tuerca", 7.0, 2.0, (-LX / 2 - 2.6, 0, LZ / 2), NIQUEL, rx, v=6, bisel_mm=0.4)
cilindro("cuerpo_bnc", 4.8, 10, (-LX / 2 - 8.6, 0, LZ / 2), NIQUEL, rx, bisel_mm=0.3)
cilindro("aislante_interno", 3.2, 0.5, (-LX / 2 - 13.8, 0, LZ / 2), TEFLON, rx)
cilindro("vivo", 0.7, 1.5, (-LX / 2 - 13.6, 0, LZ / 2), ORO, rx, v=24)
for s in (-1, 1):
    cilindro("perno_bayoneta", 0.8, 2.6, (-LX / 2 - 11.0, s * 5.6, LZ / 2), NIQUEL, (math.radians(90), 0, 0), v=24)
cilindro("terminal_bnc", 4.0, 8, (-LX / 2 + 5, 0, LZ / 2), NIQUEL, rx, bisel_mm=0.3)

# ---------- LED y botón de prueba en la cara -Y ----------
ry = (math.radians(90), 0, 0)
hl = cilindro("h_led", 2.6, 10, (-20, -LY / 2, LZ - 9), PLASTICO, ry); hueco(base, hl)
cilindro("bisel_led", 3.2, 1.2, (-20, -LY / 2 - 0.5, LZ - 9), NIQUEL, ry, bisel_mm=0.3)
bpy.ops.mesh.primitive_uv_sphere_add(radius=2.5 * MM, location=(-20 * MM, (-LY / 2 - 1.4) * MM, (LZ - 9) * MM)); led = bpy.context.active_object
led.scale.y = 0.8; led.data.materials.append(LED); led.data.shade_smooth()
pl = bpy.data.lights.new("brillo_led", "POINT"); pl.energy = 0.4; pl.color = lin("#ff8a3d"); pl.shadow_soft_size = 0.02
o = bpy.data.objects.new("brillo_led", pl); sc.collection.objects.link(o); o.location = (-20 * MM, (-LY / 2 - 6) * MM, (LZ - 9) * MM)
hb = cilindro("h_boton", 3.6, 10, (0, -LY / 2, LZ - 9), PLASTICO, ry); hueco(base, hb)
cilindro("aro_boton", 4.4, 1.4, (0, -LY / 2 - 0.6, LZ - 9), NIQUEL, ry, bisel_mm=0.35)
cilindro("boton", 3.0, 2.6, (0, -LY / 2 - 1.6, LZ - 9), PLASTICO, ry, bisel_mm=0.5)

# ---------- placa perforada con el H11L1, resistencias, diodo y capacitor ----------
PZ = 9.0
pb = caja("perforada", (46, 36, 1.6), (-22, 0, PZ), placa_perforada(), bisel_mm=0.3, seg=2)
for sx in (-1, 1):
    for sy in (-1, 1): cilindro("separador", 2.0, PZ - P, (-22 + sx * 19, sy * 14, P + (PZ - P) / 2), NIQUEL, v=6, bisel_mm=0.2)
chip = caja("H11L1", (8.8, 6.4, 3.4), (-22, 0, PZ + 0.8 + 1.7 + 0.6), NEGRO, bisel_mm=0.4)
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.6 * MM, location=(-25.4 * MM, -2.2 * MM, (PZ + 4.0) * MM)); mk = bpy.context.active_object
mk.scale.z = 0.15; mk.data.materials.append(mat("marca_pin1", "#2a2d30", 0, 0.6))
for i in range(3):
    for s in (-1, 1): caja("pata", (0.5, 1.6, 3.0), (-24.54 + i * 2.54, s * 3.9, PZ + 2.2), NIQUEL, bisel_mm=0.1, seg=1)
def resistencia(nombre, loc_mm, bandas):
    cuerpo = cilindro(nombre, 1.2, 6.2, loc_mm, mat("r_" + nombre, "#d9c7a3", 0, 0.45), rx, bisel_mm=0.5)
    for k, c in enumerate(bandas):
        cilindro("banda", 1.26, 0.6, (loc_mm[0] - 1.8 + k * 1.2, loc_mm[1], loc_mm[2]), mat(f"b{nombre}{k}", c, 0, 0.5), rx)
    for s in (-1, 1): cilindro("alambre", 0.25, 3.0, (loc_mm[0] + s * 4.6, loc_mm[1], loc_mm[2]), NIQUEL, rx, v=12)
resistencia("R1", (-36, 9, PZ + 2.2), ["#d9c43a", "#7a3fbf", "#5a3a1a", "#c9a24b"])   # 470 Ω
resistencia("R2", (-10, 10, PZ + 2.2), ["#d9c43a", "#7a3fbf", "#c43a2a", "#c9a24b"])   # 4.7 kΩ
d1 = cilindro("D1", 0.9, 3.8, (-36, -9, PZ + 2.0), mat("vidrio_d", "#d8642a", 0, 0.05, coat=1.0), rx, bisel_mm=0.4)
cilindro("catodo", 0.95, 0.6, (-34.6, -9, PZ + 2.0), NEGRO, rx)
c1 = cilindro("C1", 2.6, 1.4, (-10, -9, PZ + 4.2), mat("cer", "#2f5fae", 0, 0.5), (math.radians(90), 0, 0), bisel_mm=0.5)

# ---------- Raspberry Pi Pico (51 × 21 mm) con micro-USB hacia +X ----------
PX, PZ2 = 22, 6.5
pico = caja("pico", (51, 21, 1.0), (PX, 0, PZ2), PICO_PCB, bisel_mm=0.3, seg=2)
for sx in (-1, 1):
    for sy in (-1, 1): cilindro("separador_p", 1.8, PZ2 - P, (PX + sx * 23.5, sy * 5.7, P + (PZ2 - P) / 2), NIQUEL, v=6, bisel_mm=0.2)
caja("RP2040", (7, 7, 0.9), (PX - 1, 0, PZ2 + 0.95), NEGRO, bisel_mm=0.15, seg=1)
caja("flash", (5, 6, 0.8), (PX + 8, -3, PZ2 + 0.9), NEGRO, bisel_mm=0.12, seg=1)
caja("cristal", (3.2, 2.5, 0.8), (PX - 9, 4, PZ2 + 0.9), NIQUEL, bisel_mm=0.2, seg=1)
caja("bootsel", (4, 3.4, 1.0), (PX + 15, 5.5, PZ2 + 1.0), BLANCO, bisel_mm=0.3, seg=2)
caja("led_pico", (1.6, 0.8, 0.4), (PX + 19, -6, PZ2 + 0.7), mat("led_verde", "#4cff7a", 0, 0.1, emision=6), bisel_mm=0.1, seg=1)
usb = caja("micro_usb", (5.6, 7.6, 2.6), (PX + 24.2, 0, PZ2 + 1.8), NIQUEL, bisel_mm=0.6, seg=3)
for i in range(20):
    for s in (-1, 1): caja("pad", (1.6, 1.4, 1.06), (PX - 24.13 + i * 2.54, s * 9.9, PZ2), ORO, bisel_mm=0.15, seg=1)
h_usb = caja("h_usb", (10, 11, 6), (LX / 2, 0, PZ2 + 1.8), PLASTICO, bisel_mm=1.0); hueco(base, h_usb)
# cable USB: conector y funda saliendo por la cara +X
caja("conector_usb", (14, 9, 5), (LX / 2 + 4, 0, PZ2 + 1.8), PLASTICO, bisel_mm=1.4, seg=3)
cu = bpy.data.curves.new("cable_usb", "CURVE"); cu.dimensions = "3D"; cu.bevel_depth = 2.0 * MM; cu.bevel_resolution = 4
sp = cu.splines.new("BEZIER"); RUTAS["usb"] = pts = [(LX / 2 + 11, 0, PZ2 + 1.8), (LX / 2 + 40, 6, PZ2 - 2), (LX / 2 + 70, 30, -4), (LX / 2 + 95, 70, -4)]
sp.bezier_points.add(len(pts) - 1)
for bp, q in zip(sp.bezier_points, pts):
    bp.co = mathutils.Vector(q) * MM; bp.handle_left_type = bp.handle_right_type = "AUTO"
o = bpy.data.objects.new("cable_usb", cu); sc.collection.objects.link(o); cu.materials.append(CABLE)

# ---------- cables internos ----------
def alambre(nombre, puntos_mm, color, r=0.45):
    RUTAS[nombre] = puntos_mm
    c = bpy.data.curves.new(nombre, "CURVE"); c.dimensions = "3D"; c.bevel_depth = r * MM; c.bevel_resolution = 3
    s = c.splines.new("BEZIER"); s.bezier_points.add(len(puntos_mm) - 1)
    for bp, q in zip(s.bezier_points, puntos_mm):
        bp.co = mathutils.Vector(q) * MM; bp.handle_left_type = bp.handle_right_type = "AUTO"
    ob = bpy.data.objects.new(nombre, c); sc.collection.objects.link(ob); c.materials.append(mat("m_" + nombre, color, 0, 0.35))
alambre("vivo", [(-LX / 2 + 9, 0, LZ / 2), (-44, 4, 18), (-40.6, 9, PZ + 3)], "#c8322b")
alambre("malla", [(-LX / 2 + 9, -1, LZ / 2 - 2), (-45, -6, 15), (-38.6, -9, PZ + 3)], "#1d1f21")
alambre("3v3", [(-10, 14, PZ + 2), (5, 16, 16), (PX + 20, 9.9, PZ2 + 1.5)], "#d33b2f")
alambre("gp2", [(-14, 4, PZ + 2), (2, 2, 15), (PX - 19, 9.9, PZ2 + 1.5)], "#2f8fd8")
alambre("gnd", [(-12, -12, PZ + 2), (4, -15, 14), (PX - 16.5, -9.9, PZ2 + 1.5)], "#1d1f21")
alambre("gp15", [(PX - 10, -9.9, PZ2 + 1.5), (-10, -24, 20), (-20, -LY / 2 + 3, LZ - 9)], "#e09a2a")
alambre("gp14", [(PX - 12.5, -9.9, PZ2 + 1.5), (5, -24, 22), (0, -LY / 2 + 3, LZ - 9)], "#e8e8e8")

# ---------- animación: un pulso por TR ----------
if VIDEO:
    tapa.hide_render = True
    # clavija BNC macho y coaxial que llega del resonador por la izquierda
    cilindro("clavija", 5.7, 14, (-LX / 2 - 13, 0, LZ / 2), NIQUEL, rx, bisel_mm=0.6)
    cilindro("funda_clavija", 4.2, 9, (-LX / 2 - 24, 0, LZ / 2), PLASTICO, rx, bisel_mm=1.0)
    alambre("coax", [(-LX / 2 - 190, -95, 3), (-LX / 2 - 90, -20, 3), (-LX / 2 - 40, 0, LZ / 2 - 3), (-LX / 2 - 28, 0, LZ / 2)], "#16191b", r=2.4)

    def polilinea(pts_mm):
        """Línea central de la curva Bézier (mismos manejadores AUTO que el cable), en metros."""
        c = bpy.data.curves.new("_tmp", "CURVE"); c.dimensions = "3D"; c.resolution_u = 32
        sp_ = c.splines.new("BEZIER"); sp_.bezier_points.add(len(pts_mm) - 1)
        for bp, q in zip(sp_.bezier_points, pts_mm):
            bp.co = mathutils.Vector(q) * MM; bp.handle_left_type = bp.handle_right_type = "AUTO"
        ob = bpy.data.objects.new("_tmp", c); sc.collection.objects.link(ob); bpy.context.view_layer.update()
        me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
        v = [ob.matrix_world @ x.co for x in me.vertices]
        ob.to_mesh_clear(); bpy.data.objects.remove(ob); bpy.data.curves.remove(c)
        return v
    V = lambda *q: mathutils.Vector(q) * MM
    CHIP, RP, LEDP = V(-22, 0, PZ + 3.0), V(PX - 1, 0, PZ2 + 1.6), V(-20, -LY / 2 - 1.4, LZ - 9)
    entrada = polilinea(RUTAS["coax"]) + [V(-LX / 2 - 13, 0, LZ / 2), V(-LX / 2 + 9, 0, LZ / 2)] + polilinea(RUTAS["vivo"]) + [V(-36, 9, PZ + 2.4), CHIP]
    a_pico = [CHIP, V(-14, 4, PZ + 2)] + polilinea(RUTAS["gp2"]) + [RP]
    a_usb = [RP, V(PX + 24.2, 0, PZ2 + 1.8), V(LX / 2 + 4, 0, PZ2 + 1.8)] + polilinea(RUTAS["usb"])
    a_led = [RP, V(PX - 10, -9.9, PZ2 + 1.5)] + polilinea(RUTAS["gp15"]) + [LEDP]

    def sobre(linea, t):
        """Punto a la fracción t (0–1) de la longitud de la polilínea."""
        L = [0.0]
        for a_, b_ in zip(linea, linea[1:]): L.append(L[-1] + (b_ - a_).length)
        d = max(0.0, min(1.0, t)) * L[-1]
        for i in range(1, len(L)):
            if L[i] >= d:
                u = (d - L[i - 1]) / max(L[i] - L[i - 1], 1e-9); return linea[i - 1].lerp(linea[i], u)
        return linea[-1]
    N = 75                                    # 2.5 s a 30 cuadros: un TR
    TRAMOS_A = [(entrada, 0, 26), (a_pico, 33, 45), (a_usb, 45, 70)]
    TRAMOS_B = [(a_led, 45, 57)]
    def pos(tramos, f):
        for linea, f0, f1 in tramos:
            if f0 <= f <= f1: return sobre(linea, (f - f0) / (f1 - f0))
        return None

    bpy.context.preferences.edit.keyframe_new_interpolation_type = "CONSTANT"
    PULSO = mat("pulso", "#c8fbff", 0, 0.2, emision=120)
    def pulso(nombre, tramos):
        for k, (r, e) in enumerate([(2.1, 3.0), (1.7, 0), (1.35, 0), (1.05, 0), (0.8, 0), (0.6, 0), (0.42, 0)]):
            bpy.ops.mesh.primitive_uv_sphere_add(radius=r * MM, segments=24, ring_count=12); o = bpy.context.active_object
            o.name = f"{nombre}_{k}"; o.data.materials.append(PULSO); o.data.shade_smooth()
            lz = None
            if e:
                ld = bpy.data.lights.new(nombre + "_luz", "POINT"); ld.color = lin("#8fefff"); ld.shadow_soft_size = 0.002
                lz = bpy.data.objects.new(nombre + "_luz", ld); sc.collection.objects.link(lz)
            for f in range(N):
                q = pos(tramos, f - k)
                if q is not None: o.location = q
                fuera = q is not None and (abs(q.x) > LX / 2 * MM + 0.02 or abs(q.y) > LY / 2 * MM + 0.02)
                o.scale = (0, 0, 0) if q is None else ((1.75,) * 3 if fuera else (1, 1, 1))   # en los cables gruesos asoma como cuenta luminosa
                o.keyframe_insert("location", frame=f + 1); o.keyframe_insert("scale", frame=f + 1)
                if lz:
                    if q is not None: lz.location = q
                    ld.energy = e if q is not None else 0.0
                    lz.keyframe_insert("location", frame=f + 1); ld.keyframe_insert("energy", frame=f + 1)
    pulso("pulso_a", TRAMOS_A); pulso("pulso_b", TRAMOS_B)

    def destello(socket_owner, valor_base, picos, attr="default_value"):
        """Curva de brillo: base, sube en el pico y decae."""
        for f in range(N):
            v = valor_base
            for f0, alto, dec in picos:
                if f >= f0: v = max(v, valor_base + (alto - valor_base) * math.exp(-(f - f0) / dec))
            setattr(socket_owner, attr, v); socket_owner.keyframe_insert(attr, frame=f + 1)
    # el H11L1: su LED infrarrojo interno se insinúa como brillo frío mientras el pulso lo cruza
    m_chip = mat("h11l1", "#141618", 0.0, 0.45); chip.data.materials[0] = m_chip
    pc = next(n for n in m_chip.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    pc.inputs["Emission Color"].default_value = lin("#7fe9ff") + [1]
    destello(pc.inputs["Emission Strength"], 0.0, [(26, 6.0, 3.0)])
    pl_v = next(n for n in bpy.data.materials["led_verde"].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    destello(pl_v.inputs["Emission Strength"], 1.0, [(45, 30.0, 4.0)])
    p_led = next(n for n in LED.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    destello(p_led.inputs["Emission Strength"], 0.4, [(57, 45.0, 6.0)])
    destello(pl, 0.0, [(57, 0.9, 6.0)], attr="energy")
    sc.frame_start, sc.frame_end = 1, N; sc.render.fps = 30

# ---------- piso de acrílico negro con reflejo ----------
bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, -0.001)); piso = bpy.context.active_object
pm = mat("piso", "#050607", 0.0, 0.3 if VIDEO else 0.18, coat=0.0); piso.data.materials.append(pm)

def luz(nombre, loc, energia, color, tam, mira=(0, 0, 0.15)):
    l = bpy.data.lights.new(nombre, "AREA"); l.energy = energia; l.color = lin(color); l.size = tam
    o = bpy.data.objects.new(nombre, l); sc.collection.objects.link(o); o.location = loc
    o.rotation_euler = (mathutils.Vector(mira) - mathutils.Vector(loc)).to_track_quat("-Z", "Y").to_euler()
luz("clave", (-1.6, -2.2, 2.6), 380, "#eaf2ff", 1.6)
luz("contra", (1.8, 2.4, 1.4), 520, "#9fe7f0", 1.2)
luz("borde", (2.6, -1.0, 0.6), 260, "#ffd2a0", 0.8)
luz("cenital", (0, 0, 2.2), 260, "#ffffff", 1.2)

c = bpy.data.cameras.new("cam"); c.lens = 85; c.dof.use_dof = True; c.dof.aperture_fstop = 5.6
cam = bpy.data.objects.new("cam", c); sc.collection.objects.link(cam); sc.camera = cam
mira = mathutils.Vector((0.06, 0.06, 0.2)); cam.location = (-1.55, -2.35, 2.55); c.lens = 62
cam.rotation_euler = (mira - cam.location).to_track_quat("-Z", "Y").to_euler(); c.dof.focus_distance = (cam.location - mira).length

if VIDEO:
    mira = mathutils.Vector((0.02, 0.06, 0.06)); cam.location = (-0.75, -1.85, 2.75); c.lens = 52
    cam.rotation_euler = (mira - cam.location).to_track_quat("-Z", "Y").to_euler(); c.dof.focus_distance = (cam.location - mira).length
    c.dof.aperture_fstop = 8.0; sc.render.use_persistent_data = True
    sc.render.filepath = OUT.rstrip("/") + "/f_"; sc.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(animation=True); print("@@JSON@@", json.dumps({"ok": True, "cuadros": OUT}))
else:
    sc.render.filepath = OUT; bpy.ops.render.render(write_still=True); print("@@JSON@@", json.dumps({"ok": True, "png": OUT}))

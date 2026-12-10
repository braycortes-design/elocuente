"""Mallas para los renders del README, a partir de datos públicos.

  corteza.ply        isosuperficie del T1 sin cráneo (frontera gris/LCR)
  corteza_mapas.npz  por vértice, el máximo de cada mapa entre 0.5 y 3.5 mm hacia adentro, si supera el umbral
  fibras.json        fibras reales de la tractografía (submuestreadas)
  bisturi.json       lesión simulada y sus distancias medidas (opcional)

Uso:
  python mallas.py --anat T1.nii.gz --mapa verbos=t_verbos.nii.gz ... --umbral 3.35 \
                   [--tck CST_izq=CST_izq.tck ...] [--bisturi dedos:CST_izq] --salida DIR
"""
import argparse, os, json, numpy as np, nibabel as nb, vtk
from vtk.util import numpy_support as ns
from scipy import ndimage as ndi

ap = argparse.ArgumentParser()
ap.add_argument("--anat", required=True); ap.add_argument("--mapa", action="append", default=[])
ap.add_argument("--umbral", type=float, required=True); ap.add_argument("--tck", action="append", default=[])
ap.add_argument("--nivel", type=float, default=None, help="intensidad de la superficie; por defecto, entre LCR y gris")
ap.add_argument("--bisturi", default=None, help="MAPA:HAZ contra los que se mide la lesión simulada")
ap.add_argument("--lesion", default="-39.6,28.2,32.9,8", help="x,y,z,radio en mm del T1"); ap.add_argument("--salida", required=True)
a = ap.parse_args(); O = a.salida; os.makedirs(O, exist_ok=True)

img = nb.load(a.anat); A = img.get_fdata(); aff = img.affine; inv = np.linalg.inv(aff)
nivel = a.nivel or float(np.percentile(A[A > 0], 12))    # en T1 sin cráneo cae entre LCR y sustancia gris

def superficie(vol, nivel, nombre, sigma=0.6, suavizar=15):
    v = ndi.gaussian_filter(vol.astype(np.float32), sigma)
    im = vtk.vtkImageData(); im.SetDimensions(*v.shape)
    im.GetPointData().SetScalars(ns.numpy_to_vtk(v.ravel(order="F"), deep=True))
    fe = vtk.vtkFlyingEdges3D(); fe.SetInputData(im); fe.SetValue(0, nivel); fe.ComputeNormalsOff(); fe.Update()
    cf = vtk.vtkPolyDataConnectivityFilter(); cf.SetInputData(fe.GetOutput()); cf.SetExtractionModeToLargestRegion(); cf.Update()
    sm = vtk.vtkWindowedSincPolyDataFilter(); sm.SetInputData(cf.GetOutput()); sm.SetNumberOfIterations(suavizar)
    sm.SetPassBand(0.05); sm.NormalizeCoordinatesOn(); sm.Update(); pd = sm.GetOutput()
    cl = vtk.vtkCleanPolyData(); cl.SetInputData(pd); cl.Update(); pd = cl.GetOutput()
    pts = ns.vtk_to_numpy(pd.GetPoints().GetData())
    pd.GetPoints().SetData(ns.numpy_to_vtk((np.c_[pts, np.ones(len(pts))] @ aff.T)[:, :3].copy(), deep=True))
    nm = vtk.vtkPolyDataNormals(); nm.SetInputData(pd); nm.ConsistencyOn(); nm.AutoOrientNormalsOn(); nm.SplittingOff(); nm.Update()
    out = nm.GetOutput()
    w = vtk.vtkPLYWriter(); w.SetInputData(out); w.SetFileName(f"{O}/{nombre}.ply"); w.SetFileTypeToBinary(); w.Write()
    print(nombre, out.GetNumberOfPolys(), "triángulos, nivel", round(nivel, 1))
    return ns.vtk_to_numpy(out.GetPoints().GetData()).copy(), ns.vtk_to_numpy(out.GetPointData().GetNormals()).copy()

P, Nn = superficie(A, nivel, "corteza")
mapas, vals = {}, {}
for m in a.mapa:
    k, f = m.split("=", 1)
    t = nb.load(f).get_fdata() * (A > 0); mapas[k] = t; mx = np.zeros(len(P), np.float32)
    for d in np.arange(0.5, 4.0, 0.5):
        q = np.c_[P - Nn * d, np.ones(len(P))] @ inv.T
        mx = np.maximum(mx, ndi.map_coordinates(t, q[:, :3].T, order=1, mode="constant"))
    vals[k] = np.where(mx >= a.umbral, mx, 0).astype(np.float32); print(k, "vértices sobre el umbral", int((vals[k] > 0).sum()))
np.savez_compressed(f"{O}/corteza_mapas.npz", **vals)

fib = {}
for x in a.tck:
    k, f = x.split("=", 1); s = nb.streamlines.load(f).streamlines
    idx = np.random.default_rng(0).permutation(len(s))
    fib[k] = [np.asarray(s[i])[:: max(1, len(s[i]) // 60)].round(2).tolist() for i in idx if len(s[i]) >= 6][:900]
    print(k, len(s), "fibras ->", len(fib[k]))
json.dump(fib, open(f"{O}/fibras.json", "w"))
c = np.argwhere(A > 0); cen = (np.c_[c, np.ones(len(c))] @ aff.T)[:, :3].mean(0)
json.dump({"centro_mm": cen.round(2).tolist(), "umbral": a.umbral}, open(f"{O}/centro.json", "w"))

if a.bisturi:   # lesión simulada (esfera); distancia borde a borde al mapa y a las fibras, como en p6_bisturi
    km, kh = a.bisturi.split(":"); t = mapas[km]
    *centro, radio = [float(x) for x in a.lesion.split(",")]; centro = np.array(centro)
    haz = np.concatenate([np.asarray(l) for l in fib[kh]])
    act = (np.c_[np.argwhere(t >= a.umbral), np.ones(int((t >= a.umbral).sum()))] @ aff.T)[:, :3]
    da = np.linalg.norm(act - centro, axis=1); dh = np.linalg.norm(haz - centro, axis=1)
    d_act = max(0.0, da.min() - radio); d_haz = max(0.0, dh.min() - radio)
    borde = lambda q: centro + (q - centro) / np.linalg.norm(q - centro) * radio   # punto del borde de la lesión hacia q
    pa, ph = act[da.argmin()], haz[dh.argmin()]
    json.dump({"centro_mm": centro.round(2).tolist(), "radio_mm": radio, "mapa": km, "haz": kh,
               "distancia_mapa_mm": round(float(d_act), 1), "distancia_haz_mm": round(float(d_haz), 1),
               "volumen_ml": round(4 / 3 * np.pi * radio ** 3 / 1000, 1),
               "segmento_mapa": [borde(pa).round(2).tolist(), pa.round(2).tolist()],
               "segmento_haz": [borde(ph).round(2).tolist(), ph.round(2).tolist()]}, open(f"{O}/bisturi.json", "w"), indent=1)
    print("bisturí", open(f"{O}/bisturi.json").read())

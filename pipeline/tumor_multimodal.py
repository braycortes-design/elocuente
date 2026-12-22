"""Inferencia local de investigación con nnU-Net v2 para una indicación explícita.

Las cuatro series y la máscara cerebral deben proceder de la misma RM y estar
registradas en la rejilla de análisis T1 RAS. El llamador verifica la identidad,
el registro multimodal y la correspondencia de las secuencias. Aquí se comprueba
la geometría, se aplican los pesos locales y se produce un borrador para revisión.

Los pesos se conservan fuera del repositorio. Las dos publicaciones de Zenodo
citadas en MODELOS se distribuyen bajo CC BY 4.0. No se descargan modelos al
procesar, ni se envía información fuera del equipo. La partición 0 sin espejado
no reproduce los conjuntos de modelos de los concursos BraTS.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import nibabel as nib
import numpy as np


PREVIO = "glioma_adulto_previo"
TRATADO = "glioma_adulto_tratado"
MODELOS = {
    PREVIO: {
        "directorio": "nnunet_results/Dataset002_BRATS19",
        "metodo": "nnU-Net v2 · BAMF Health · BraTS 2021 · glioma adulto antes del tratamiento",
        "fuente": "Murugesan, Van Oss y McCrumb (2024). https://doi.org/10.5281/zenodo.11582627",
        "canales": ("t1", "t1c", "t2", "flair"),
        # dataset.json de BAMF describe las clases 1 y 2 en el orden contrario
        # al reto BraTS 2021. No atribuirles un tejido sin validar la conversión.
        "clases": {0: 0, 1: 1, 2: 2, 4: 3},
        "sha256": (
            "26b3f6909a4417df27d13b169c2eece4839752aed03448ead08cbba1ab74d1eb",
            "504b6278db2aee6b8dacf8d4ac21578a906f8184f4cdf652d23053ade0852b64",
            "82261f2482f9502249aa6eb3f05b0412a47f070afdbe91a3673c7ac5c6f55c01",
        ),
    },
    TRATADO: {
        "directorio": ("brats24_faking_it/extraido/Segmentation_Tasks/nnUNet/"
                       "nnUNet_results/Dataset241_BraTS_2024_Real"),
        "metodo": "nnU-Net v2 · Faking_it · BraTS 2024 Dataset241 · glioma adulto tratado",
        "fuente": "Ferreira et al., Faking_it (2024). https://doi.org/10.5281/zenodo.14001262",
        "canales": ("t1c", "t1", "flair", "t2"),
        # Etiquetas internas del entrenamiento, previas a la reconversión al reto.
        # whole tumor = 1,2,3, tumor core = 2,3, enhancing = 3, cavity = 4.
        "clases": {0: 0, 1: 1, 2: 2, 3: 3, 4: 4},
        "sha256": (
            "2dd710828b7a9d0cb6fc9b34277094495be9a6a60a3c81eca20287fb01279b96",
            "b89f0d218739af5c70da5ed2786b71a6e63c573169ede21098f35a8505957c6b",
            "21a626a08262b4c64bdea38123fe461eade377bcde1b3fdd3dcd64894447c2dc",
        ),
    },
}

REGIONES = {
    PREVIO: {1: "Zona 1 · BAMF", 2: "Zona 2 · BAMF", 3: "Componente con realce"},
    TRATADO: {1: "Hiperintensidad FLAIR periférica", 2: "Núcleo sin realce",
              3: "Componente con realce", 4: "Cavidad de resección"},
}
ARCHIVOS = ("dataset.json", "plans.json", "fold_0/checkpoint_final.pth")
SALIDAS = ("lesion.nii.gz", "subregiones.nii.gz", "lesion.json")


class _Bloqueo(Exception):
    """Motivo controlado que se puede mostrar sin exponer datos del estudio."""


class _FalloCUDA(Exception):
    """Reiniciar el proceso evita reutilizar un contexto CUDA averiado."""


_SALIDA_CUDA = 75


def _dispositivo(torch):
    modo = os.environ.get("SUITE_DISPOSITIVO", "auto")
    if modo not in ("auto", "cpu", "cuda"):
        raise _Bloqueo("Dispositivo de cálculo desconocido.")
    if modo == "cpu":
        return "cpu"
    try:
        if torch.cuda.is_available():
            return "cuda"
    except (OSError, RuntimeError) as exc:
        raise _FalloCUDA from exc
    if modo == "cuda":
        raise _Bloqueo("La GPU solicitada no está disponible en el entorno de nnU-Net.")
    return "cpu"


def _pesos(modelo):
    raiz = Path(os.environ.get("SUITE_BRASEG", Path.home() / "proyectos/braseg"))
    directorio = raiz / modelo["directorio"] / "nnUNetTrainer__nnUNetPlans__3d_fullres"
    # nnUNet carga pesos con torch.load y lee estructuras de los planes. Sólo
    # admitimos las versiones locales verificadas de los tres archivos.
    for relativo, huella in zip(ARCHIVOS, modelo["sha256"]):
        archivo = directorio / relativo
        if not archivo.is_file():
            raise _Bloqueo("Faltan los pesos o los planes de nnU-Net en la Spark.")
        h = hashlib.sha256()
        with archivo.open("rb") as f:
            for parte in iter(lambda: f.read(1024 * 1024), b""):
                h.update(parte)
        if h.hexdigest() != huella:
            raise _Bloqueo("Los pesos o los planes de nnU-Net difieren de la versión comprobada.")
    return directorio


def _cargar(rutas, canales):
    referencia = nib.load(str(rutas["t1"]))
    afin = referencia.affine
    escala = nib.affines.voxel_sizes(afin)
    if (len(referencia.shape) != 3 or min(referencia.shape) < 16 or np.prod(referencia.shape) > 16_000_000
            or not np.isfinite(afin).all() or not np.allclose(afin[:3, :3], np.diag(escala), atol=.001)
            or not np.allclose(escala, 2, atol=.001)):
        raise _Bloqueo("Se necesita la rejilla T1 de análisis RAS de 2 mm.")
    datos = []
    for campo in ("cerebro", *canales):
        img = nib.load(str(rutas[campo]))
        if (img.shape != referencia.shape or img.header.get_xyzt_units()[0] != "mm"
                or not np.allclose(img.affine, afin, rtol=0, atol=.001)):
            raise _Bloqueo("Las cuatro series y la máscara deben compartir la geometría del T1 en mm.")
        volumen = img.get_fdata(dtype=np.float32)
        if not np.isfinite(volumen).all():
            raise _Bloqueo("Hay intensidades no finitas. Revisa las series registradas.")
        if campo == "cerebro":
            mascara = volumen > 0
            if mascara.sum() < 1000:
                raise _Bloqueo("No hay una máscara cerebral utilizable.")
            continue
        if np.ptp(volumen[mascara]) <= 0 or not np.any(volumen[mascara] > 0):
            raise _Bloqueo("Una serie carece de contraste dentro de la máscara cerebral.")
        v = np.where(mascara, volumen, np.float32(0))
        if any(np.array_equal(v, anterior) for anterior in datos):
            raise _Bloqueo("Hay dos series idénticas. Comprueba T1, T1 con contraste, T2 y FLAIR.")
        datos.append(v)
    # SimpleITKIO usa Z,Y,X, con los canales al inicio. nnU-Net se encarga de
    # su remuestreo interno a 1 mm y de volver a la forma original.
    return referencia, mascara, np.stack([v.T for v in datos]), tuple(escala[::-1])


def _inferir(directorio, matriz, espaciado):
    import torch
    from nnunetv2.inference.predict_from_raw_data import nnUNetPredictor

    torch.set_num_threads(8)
    dispositivo = _dispositivo(torch)
    gpu = dispositivo == "cuda"
    try:
        predictor = nnUNetPredictor(device=torch.device(dispositivo), use_mirroring=False,
                                   allow_tqdm=False, perform_everything_on_device=gpu)
        predictor.initialize_from_trained_model_folder(str(directorio), use_folds=(0,))
        # Comprobar los tensores de los parches, incluso si la biblioteca decide
        # acumular la salida en CPU para ahorrar memoria de la GPU.
        usados = set()
        def registrar(_red, entradas):
            usados.add(entradas[0].device.type)
        gancho = predictor.network.register_forward_pre_hook(registrar)
        try:
            if gpu:
                torch.cuda.synchronize()
            inicio = time.perf_counter()
            pred = predictor.predict_single_npy_array(matriz, {"spacing": espaciado})
            if gpu:
                torch.cuda.synchronize()
            segundos = time.perf_counter() - inicio
        finally:
            gancho.remove()
        if usados != {dispositivo}:
            raise _Bloqueo("No se pudo verificar el dispositivo de la red.")
        return np.asarray(pred).T, dispositivo, round(segundos, 4)
    except RuntimeError as exc:
        if gpu:
            raise _FalloCUDA from exc
        raise


def _guardar(datos, referencia, ruta):
    imagen = nib.Nifti1Image(datos.astype(np.uint8), referencia.affine)
    imagen.set_qform(referencia.affine, code=1)
    imagen.set_sform(referencia.affine, code=1)
    imagen.header.set_xyzt_units("mm")
    nib.save(imagen, str(ruta))


def _exportar(pred, referencia, cerebro, indicacion, dispositivo, carpeta, *, prediccion_s=None):
    modelo = MODELOS[indicacion]
    clases = modelo["clases"]
    if pred.shape != referencia.shape or not np.all(np.isin(pred, list(clases))):
        raise _Bloqueo("La red devolvió una geometría o una etiqueta inesperada.")
    etiquetas = np.zeros(pred.shape, dtype=np.uint8)
    for original, codigo in clases.items():
        etiquetas[cerebro & (pred == original)] = codigo
    lesion = (etiquetas > 0) & (etiquetas != 4)
    if not lesion.any():
        raise _Bloqueo("Sin máscara propuesta para revisar. Esto no descarta una lesión.")
    voxel_ml = abs(float(np.linalg.det(referencia.affine[:3, :3]))) / 1000
    regiones = []
    for codigo, nombre in REGIONES[indicacion].items():
        n = int(np.count_nonzero(etiquetas == codigo))
        regiones.append({"codigo": codigo, "nombre": nombre, "voxeles": n, "volumen_ml": round(n * voxel_ml, 4)})
    info = {
        "estado": "borrador", "borrador": True, "indicacion": indicacion,
        "mensaje": "Borrador multimodal disponible. Revisa la máscara y el registro en las cuatro series.",
        "metodo": modelo["metodo"] + " · partición 0 sin espejado", "dispositivo": dispositivo,
        "canales": list(modelo["canales"]), "sha256_pesos": modelo["sha256"][2],
        "fuente": modelo["fuente"] + " · CC BY 4.0 · https://creativecommons.org/licenses/by/4.0/",
        "volumetria": "Vóxeles por etiqueta × valor absoluto del determinante del afín T1 en mm³ / 1000. "
                      "Máscara = unión de etiquetas 1, 2 y 3 dentro del cerebro extraído.",
        "lesion_ml": round(int(lesion.sum()) * voxel_ml, 4), "regiones": regiones,
        "voxeles_excluidos_fuera_cerebro": int(np.count_nonzero((pred > 0) & ~cerebro)),
        "limitaciones": [
            "Borrador de investigación para el perfil elegido. La indicación procede del usuario.",
            "Los pesos se entrenaron en imágenes preprocesadas. Remuestrear el T1 de análisis de 2 a 1 mm "
            "dentro de la red no recupera el detalle original. La salida vuelve a la rejilla de 2 mm.",
            "Se usa una partición del modelo. Falta validar esta configuración con datos locales.",
            "La hiperintensidad periférica puede tener varias causas. Confirma cada componente en la RM original.",
        ],
    }
    if prediccion_s is not None:
        info["prediccion_s"] = prediccion_s
    if indicacion == PREVIO:
        info["limitaciones"].insert(0,
            "Las zonas 1 y 2 de BAMF conservan el número predicho. El descriptor del modelo y BraTS 2021 "
            "usan códigos opuestos para edema y núcleo. No se ha verificado la conversión en el entrenamiento. "
            "Revisa ambas zonas sin atribuirles un tejido. La etiqueta 3 del visor corresponde al realce "
            "predicho por la clase 4 de BAMF.")
    else:
        info["limitaciones"].append("La cavidad se guarda por separado y se excluye de la máscara de lesión.")
    _guardar(lesion, referencia, carpeta / SALIDAS[0])
    _guardar(etiquetas, referencia, carpeta / SALIDAS[1])
    (carpeta / SALIDAS[2]).write_text(json.dumps(info, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return info


def _ejecutar(indicacion, carpeta, rutas):
    modelo = MODELOS[indicacion]
    referencia, cerebro, matriz, espaciado = _cargar(rutas, modelo["canales"])
    pred, dispositivo, segundos = _inferir(_pesos(modelo), matriz, espaciado)
    return _exportar(pred, referencia, cerebro, indicacion, dispositivo, carpeta, prediccion_s=segundos)


def _error(mensaje):
    return {"estado": "bloqueado", "borrador": False, "mensaje": mensaje, "regiones": [], "metodo": ""}


def segmentar(t1, t1c, t2, flair, cerebro, salida, *, indicacion, timeout=240):
    """Ejecuta el modelo seleccionado en un proceso independiente con plazo acotado.

    En caso de bloqueo no se sustituye el modelo con otra red ni con un umbral.
    La salida debe ser una carpeta de trabajo nueva o sin resultados anteriores.
    """
    if indicacion not in (PREVIO, TRATADO):
        return _error("Elige el perfil de glioma adulto antes del tratamiento o tratado.")
    python = Path(os.environ.get("SUITE_PY_BRASEG", Path.home() / "miniconda/envs/braseg/bin/python"))
    if not python.is_file():
        return _error("Falta el entorno de nnU-Net en la Spark.")
    try:
        if timeout <= 0:
            return _error("Tiempo agotado para la segmentación multimodal.")
        salida = Path(salida)
        salida.mkdir(mode=0o700, parents=True, exist_ok=True)
        if any((salida / nombre).exists() for nombre in SALIDAS):
            return _error("Se requiere una carpeta nueva para este análisis.")
        with tempfile.TemporaryDirectory(dir=salida) as tmp:
            env = dict(os.environ, OMP_NUM_THREADS="8", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="8",
                       nnUNet_compile="f", MPLCONFIGDIR=tmp, TMPDIR=tmp, PYTHONNOUSERSITE="1")
            if env.get("SUITE_DISPOSITIVO") == "cpu":
                env["CUDA_VISIBLE_DEVICES"] = ""
            args = [python, "-B", Path(__file__).resolve(), indicacion, tmp, t1, t1c, t2, flair, cerebro]
            inicio = time.perf_counter()
            reintento = False
            while True:
                restante = timeout - (time.perf_counter() - inicio)
                if restante <= 0:
                    raise subprocess.TimeoutExpired(args, timeout)
                proceso = subprocess.run(args, timeout=restante, env=env,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if proceso.returncode != _SALIDA_CUDA:
                    proceso.check_returncode()
                    break
                if env.get("SUITE_DISPOSITIVO", "auto") != "auto":
                    return _error("Falló la ejecución de nnU-Net en la GPU.")
                reintento = True
                env = dict(env, SUITE_DISPOSITIVO="cpu", CUDA_VISIBLE_DEVICES="")
            total = time.perf_counter() - inicio
            info = json.loads((Path(tmp) / SALIDAS[2]).read_text(encoding="utf-8"))
            if info["estado"] == "borrador":
                info.update(segundos=round(total, 4), reintento_cpu=reintento)
                info["fuente_tiempos"] = ("Reloj monotónico de la Spark. Segundos desde el arranque del "
                    "segmentador hasta su salida, incluida la carga. La predicción incluye el remuestreo "
                    "de nnU-Net. Se excluyen el registro y la transferencia de las series.")
                if reintento:
                    info["limitaciones"].append("Falló la ejecución en GPU. El mismo modelo terminó en CPU. "
                                                "El tiempo total incluye los dos intentos.")
                for archivo in SALIDAS[:2]:
                    (Path(tmp) / archivo).rename(salida / archivo)
                (salida / SALIDAS[2]).write_text(json.dumps(info, ensure_ascii=False, allow_nan=False), encoding="utf-8")
            return info
    except subprocess.TimeoutExpired:
        return _error("Tiempo agotado para la segmentación multimodal.")
    except (OSError, TypeError, ValueError, KeyError, subprocess.SubprocessError):
        return _error("No se pudo ejecutar nnU-Net. Comprueba las cuatro series y el entorno de la Spark.")


if __name__ == "__main__":
    # Subproceso interno. No se escriben identificadores, rutas ni salidas de bibliotecas en el informe.
    seleccion, carpeta, *entradas = sys.argv[1:]
    try:
        _ejecutar(seleccion, Path(carpeta), dict(zip(("t1", "t1c", "t2", "flair", "cerebro"), entradas)))
    except _FalloCUDA:
        sys.exit(_SALIDA_CUDA)
    except _Bloqueo as exc:
        (Path(carpeta) / SALIDAS[2]).write_text(json.dumps(_error(str(exc))), encoding="utf-8")

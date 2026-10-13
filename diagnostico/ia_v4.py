"""Motor de diagnóstico v4: detector de hojas YOLO11m + ensamble de 5 clasificadores YOLO11m-cls con TTA.

Porta al aplicativo la inferencia de C:\\cafe_ai\\v4 (analyze.py, cls_infer.py, crops.py) sin depender de Django,
para poder probarlo por separado. Diferencias con el original:
  * elige el dispositivo solo (GPU si hay CUDA, si no CPU) en lugar de exigir la GPU 0;
  * el TTA de 8 vistas se puede apagar (CAFE_V4_TTA=0) para acelerar la inferencia en CPU;
  * verifica la huella SHA-256 de cada peso antes de cargarlo (los .pt de Ultralytics usan pickle).

Requiere `ultralytics` y `opencv` (ver requirements.txt). Si no están instalados, `disponible()` devuelve False y el
aplicativo sigue funcionando con los modelos EfficientNet.
"""
import json
import threading
import time
from pathlib import Path

import numpy as np

MARGEN = 0.12
MARGEN_MIN = 0.02
NIVELES = ("alta", "media", "baja")


# ---------------------------------------------------------------------------- recorte (igual a crops.py de v4)
def recorte_cuadrado(img, caja, lado, margen=MARGEN):
    """img RGB HxWx3; caja=(x0,y0,x1,y1) en píxeles. Ventana cuadrada con margen; si no cabe, relleno desenfocado."""
    import cv2
    H, W = img.shape[:2]
    x0, y0, x1, y1 = caja
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    lead = max(x1 - x0, y1 - y0)
    relleno = True
    for m in (margen, (margen + MARGEN_MIN) / 2, MARGEN_MIN):
        s = max(8, int(round(lead * (1 + 2 * m))))
        if s <= min(W, H):
            relleno = False
            break
    izq, arr = cx - s / 2, cy - s / 2
    if s <= W:
        izq = min(max(izq, 0), W - s)
    if s <= H:
        arr = min(max(arr, 0), H - s)
    izq, arr = int(round(izq)), int(round(arr))
    if not relleno:
        c = img[arr:arr + s, izq:izq + s]
    else:
        ix0, iy0, ix1, iy1 = max(izq, 0), max(arr, 0), min(izq + s, W), min(arr + s, H)
        region = img[iy0:iy1, ix0:ix1]
        if region.size == 0:
            region, ix0, iy0 = img, 0, 0
        fondo = cv2.GaussianBlur(cv2.resize(region, (s, s), interpolation=cv2.INTER_AREA), (0, 0), max(3.0, s / 18))
        c = fondo.copy()
        rh, rw = region.shape[:2]
        dx, dy = ix0 - izq, iy0 - arr
        c[dy:dy + rh, dx:dx + rw] = region
    interp = cv2.INTER_AREA if c.shape[0] > lado else cv2.INTER_CUBIC
    return cv2.resize(c, (lado, lado), interpolation=interp)


def diedral(img, k):
    """k en 0..7: rotaciones de 90 grados con y sin volteo horizontal."""
    r = np.rot90(img, k % 4)
    if k >= 4:
        r = r[:, ::-1]
    return np.ascontiguousarray(r)


def nivel_de(prob, t_alta, t_media):
    return "alta" if prob >= t_alta else ("media" if prob >= t_media else "baja")


def media_geometrica(lista_probs):
    """Diagnóstico agregado de la planta: media geométrica de las distribuciones de varias hojas."""
    P = np.log(np.clip(np.asarray(lista_probs, dtype=float), 1e-6, 1))
    m = np.exp(P.mean(0))
    return m / m.sum()


def suprimir_contenedoras(cajas, puntajes, umbral=0.85):
    """Descarta cajas que envuelven por completo a 2 o más cajas más confiables (falsos positivos tipo 'rama')."""
    conservar = []
    for i in range(len(cajas)):
        dentro = 0
        for j in range(len(cajas)):
            if i == j or puntajes[j] <= puntajes[i]:
                continue
            ix0, iy0 = max(cajas[i][0], cajas[j][0]), max(cajas[i][1], cajas[j][1])
            ix1, iy1 = min(cajas[i][2], cajas[j][2]), min(cajas[i][3], cajas[j][3])
            inter = max(0, ix1 - ix0) * max(0, iy1 - iy0)
            aj = (cajas[j][2] - cajas[j][0]) * (cajas[j][3] - cajas[j][1])
            if aj > 0 and inter / aj >= umbral:
                dentro += 1
        if dentro < 2:
            conservar.append(i)
    return conservar


class MotorV4:
    """Carga perezosa y compartida de los 6 pesos; `analizar` es seguro entre hilos."""

    def __init__(self, carpeta, tta=True, dispositivo=None, verificar=None):
        self.carpeta = Path(carpeta)
        self.cfg = json.loads((self.carpeta / "final_config.json").read_text(encoding="utf-8"))
        self.tta = tta
        self._verificar = verificar
        self._lock = threading.Lock()
        self._det = None
        self._clfs = None
        self.dispositivo = dispositivo
        self.t_alta = float(self.cfg.get("t_high", 0.999))
        self.t_media = float(self.cfg.get("t_mid", 0.95))
        self.lado_cls = int(self.cfg.get("cls_imgsz", 448))
        self.min_hoja = int(self.cfg.get("min_leaf_px", 40))
        self.nombres = None

    def rutas(self):
        nombre = lambda r: Path(r).name  # final_config.json guarda rutas relativas tipo models/cls/s1_f0.pt
        det = self.carpeta / nombre(self.cfg["detector"])
        cls = [self.carpeta / "cls" / nombre(r) for r in self.cfg["classifiers"]]
        return det, cls

    def _cargar(self):
        if self._det is not None:
            return
        import torch
        from ultralytics import YOLO
        if self.dispositivo is None:
            self.dispositivo = 0 if torch.cuda.is_available() else "cpu"
        det, cls = self.rutas()
        for r in [det] + cls:
            if self._verificar:
                self._verificar(r)
        self._det = YOLO(str(det))
        self._clfs = [YOLO(str(r)) for r in cls]
        n = self._clfs[0].names
        self.nombres = [n[i] for i in range(len(n))]
        for m in self._clfs[1:]:
            if [m.names[i] for i in range(len(m.names))] != self.nombres:
                raise RuntimeError("Los clasificadores del ensamble no comparten clases.")

    # ------------------------------------------------------------------ etapas
    def detectar(self, img, conf=0.25, iou=0.5):
        import cv2
        import torch
        from torchvision.ops import nms
        H, W = img.shape[:2]
        m = max(H, W)
        tamanos = {int(np.clip(round(m * f / 32) * 32, 288, 1280)) for f in (0.75, 1.0, 1.25, 1.5)}
        if m >= 832:
            tamanos.add(int(self.cfg.get("det_imgsz", 832)))
        bgr = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)  # Ultralytics espera BGR en arrays numpy
        todas_b, todas_s = [], []
        for t in sorted(tamanos):
            r = self._det.predict(bgr, imgsz=t, conf=conf, iou=iou, verbose=False, device=self.dispositivo, max_det=100)[0]
            if r.boxes is not None and len(r.boxes):
                todas_b.append(r.boxes.xyxy.cpu()); todas_s.append(r.boxes.conf.cpu())
        if not todas_b:
            return np.zeros((0, 4)), np.zeros(0)
        b, s = torch.cat(todas_b), torch.cat(todas_s)
        k = nms(b, s, iou)
        b, s = b[k].numpy(), s[k].numpy()
        k = suprimir_contenedoras(b, s)
        return b[k], s[k]

    def clasificar(self, recortes, lote=32):
        import cv2
        vistas = list(range(8)) if self.tta else [0]
        planos = [cv2.cvtColor(diedral(im, k), cv2.COLOR_RGB2BGR) for im in recortes for k in vistas]
        acum = None
        for m in self._clfs:
            salidas = []
            for i in range(0, len(planos), lote):  # Ultralytics ignora `batch` con listas de arrays
                res = m.predict(planos[i:i + lote], imgsz=self.lado_cls, device=self.dispositivo, verbose=False)
                salidas += [r.probs.data.cpu().numpy() for r in res]
            P = np.stack(salidas).reshape(len(recortes), len(vistas), -1).mean(1)
            acum = P if acum is None else acum + P
        return acum / len(self._clfs)

    def analizar(self, img, modo="auto"):
        """img RGB. modo: 'hoja', 'planta' o 'auto'. Devuelve dict con modo usado, hojas y diagnóstico agregado."""
        with self._lock:
            self._cargar()
            inicio = time.perf_counter()
            H, W = img.shape[:2]
            cajas, puntajes = self.detectar(img)
            par = [(b, s) for b, s in zip(cajas, puntajes) if min(b[2] - b[0], b[3] - b[1]) >= self.min_hoja]
            # Sin ninguna hoja detectada NO se clasifica: diagnosticar la foto completa daría un resultado para
            # cualquier imagen (una pared, una mano). El aplicativo le pide al usuario otra foto.
            if not par:
                return {"sin_hoja": True, "modo": modo, "ancho": W, "alto": H, "hojas": [], "probs": {},
                        "tiempo_ms": round((time.perf_counter() - inicio) * 1000),
                        "dispositivo": "GPU" if self.dispositivo not in ("cpu", None) else "CPU", "tta": self.tta}
            if modo == "hoja" or (modo == "auto" and len(par) <= 1):
                par = [max(par, key=lambda t: (t[0][2] - t[0][0]) * (t[0][3] - t[0][1]))]
                usado = "hoja"
            else:
                usado = "planta"
            P = self.clasificar([recorte_cuadrado(img, b, self.lado_cls) for b, _ in par])
            hojas = []
            for (b, s), p in zip(par, P):
                k = int(p.argmax())
                hojas.append({
                    "caja": [round(float(v), 1) for v in b], "conf_deteccion": round(float(s), 3),
                    "clase": self.nombres[k], "prob": float(p[k]), "nivel": nivel_de(float(p[k]), self.t_alta, self.t_media),
                    "probs": {n: float(v) for n, v in zip(self.nombres, p)},
                })
            agregado = media_geometrica(P) if len(P) > 1 else P[0]
            return {
                "modo": usado, "ancho": W, "alto": H, "hojas": hojas,
                "probs": {n: float(v) for n, v in zip(self.nombres, agregado)},
                "tiempo_ms": round((time.perf_counter() - inicio) * 1000),
                "dispositivo": "GPU" if self.dispositivo not in ("cpu", None) else "CPU", "tta": self.tta,
            }

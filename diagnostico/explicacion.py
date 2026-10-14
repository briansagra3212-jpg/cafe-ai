"""Mapa de calor Grad-CAM: qué zonas de la hoja pesaron más en la clase que eligió el modelo.

Grad-CAM (Selvaraju et al., 2017) pondera los mapas de activación de la última capa convolucional con el gradiente de la
clase predicha. No cambia el diagnóstico: lo explica.
  * EfficientNet-B0/B2: última etapa de `features` sobre la foto completa redimensionada.
  * IA v4: capa convolucional de la cabeza `Classify` de los 5 clasificadores YOLO11m-cls, sobre el mismo recorte de 448 px
    de la hoja principal que usó el diagnóstico; se promedian los 5 mapas (sin TTA).
El PNG resultante se guarda en MEDIA_ROOT/mapas/ y se reutiliza.
"""
import copy
import io

import numpy as np
import torch
from PIL import Image, ImageOps

# Rampa secuencial cálida (naranja → amarillo claro): contrasta con el verde de la hoja; transparente donde no hay señal.
RAMPA = [(0.0, (186, 60, 20)), (0.55, (235, 104, 52)), (1.0, (255, 226, 140))]


def _colorear(cam):
    """cam (H, W) en 0..1 → RGBA con alfa proporcional a la intensidad."""
    h, w = cam.shape
    rgb = np.zeros((h, w, 3), dtype=np.float32)
    for (t0, c0), (t1, c1) in zip(RAMPA, RAMPA[1:]):
        m = (cam >= t0) & (cam <= t1)
        f = ((cam - t0) / (t1 - t0))[..., None]
        rgb = np.where(m[..., None], np.array(c0) + (np.array(c1) - np.array(c0)) * f, rgb)
    alfa = np.clip((cam - 0.15) / 0.6, 0, 1) * 0.78
    return np.dstack([rgb, alfa * 255]).astype(np.uint8)


def superponer(base, cam):
    """Imagen base RGB + mapa (h, w) en 0..1 → PNG (bytes) de la base con el mapa encima."""
    capa = Image.fromarray(_colorear(np.asarray(Image.fromarray((cam * 255).astype(np.uint8)).resize(base.size, Image.BICUBIC),
                                                dtype=np.float32) / 255), "RGBA")
    return _jpeg(Image.alpha_composite(base.convert("RGBA"), capa).convert("RGB"))


def _jpeg(imagen):
    buf = io.BytesIO()
    imagen.convert("RGB").save(buf, "JPEG", quality=88)
    return buf.getvalue()


def _normalizar(cam):
    cam = np.maximum(cam, 0)
    return cam / cam.max() if cam.max() > 0 else cam


def copia_con_gradientes(red):
    """Copia del modelo con tensores normales: los pesos creados o fusionados dentro de `torch.inference_mode` (carga en
    caché de EfficientNet, fusión de capas de Ultralytics en la primera predicción) no admiten gradientes."""
    return copy.deepcopy(red).eval()


def gradcam(red, capa, entrada, clase, logits_de=lambda salida: salida):
    """Grad-CAM genérico: `capa` es el módulo de `red` cuya salida (N, C, h, w) se explica."""
    activ = {}

    def guardar(_m, _i, salida):
        salida.retain_grad()
        activ["a"] = salida

    gancho = capa.register_forward_hook(guardar)
    try:
        with torch.enable_grad():
            entrada = entrada.clone().requires_grad_(True)
            logits = logits_de(red(entrada))
            red.zero_grad(set_to_none=True)
            logits[0, clase].backward()
        a, g = activ["a"].detach()[0], activ["a"].grad.detach()[0]
    finally:
        gancho.remove()
    pesos = g.mean(dim=(1, 2))
    return _normalizar((pesos[:, None, None] * a).sum(0).float().cpu().numpy())


def _logits_yolo(salida):
    # Classify devuelve (probabilidades, logits) en evaluación; en modo export sólo las probabilidades.
    if isinstance(salida, (tuple, list)):
        return salida[1] if len(salida) > 1 else torch.log(salida[0].clamp_min(1e-9))
    return torch.log(salida.clamp_min(1e-9))


def mapa_efficientnet(imagen, model_key, clase):
    from torchvision import transforms
    from .inference import MODEL_SPECS, get_model
    spec = MODEL_SPECS[model_key]
    red = copia_con_gradientes(get_model(model_key))
    x = transforms.Compose([transforms.Resize((spec["size"], spec["size"])), transforms.ToTensor(),
                            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])])(imagen).unsqueeze(0)
    return imagen, gradcam(red, red.features[-1], x, clase)


def mapa_yolo_cls(clasificadores, recorte, clase):
    """recorte RGB (lado, lado, 3) uint8; promedio de Grad-CAM de los clasificadores YOLO (nn.Module ClassificationModel)."""
    mapas = []
    for original in clasificadores:
        red = copia_con_gradientes(original)
        cabeza = red.model[-1]
        p = next(red.parameters())
        x = torch.from_numpy(np.array(recorte, dtype=np.uint8)).permute(2, 0, 1).float().div(255).unsqueeze(0).to(p.device, p.dtype)
        mapas.append(gradcam(red, cabeza.conv, x, clase, _logits_yolo))
    return _normalizar(np.mean(mapas, axis=0))


def mapa_v4(imagen, diagnostico, clave):
    from .ia_v4 import recorte_cuadrado
    from .inference import motor_v4
    motor = motor_v4()
    hojas = (diagnostico.detalle_ia or {}).get("hojas") or []
    with motor._lock:
        motor._cargar()
        clase = motor.nombres.index(clave)
        arr = np.asarray(imagen)
        caja = max(hojas, key=lambda h: (h["caja"][2] - h["caja"][0]) * (h["caja"][3] - h["caja"][1]))["caja"] if hojas \
            else [0, 0, imagen.width, imagen.height]
        recorte = recorte_cuadrado(arr, caja, motor.lado_cls)
        cam = mapa_yolo_cls([m.model for m in motor._clfs], recorte, clase)
    return Image.fromarray(recorte), cam


def generar(diagnostico):
    """(base, mapa): JPEG del encuadre analizado (foto completa o recorte de la hoja en v4) y el mismo con el mapa encima."""
    from .agronomia import clave_de
    from .inference import LABELS, resolver_modelo
    clave = clave_de(diagnostico.deficiencia)
    if clave not in LABELS:
        raise ValueError("Clase desconocida")
    with diagnostico.foto.open("rb") as f:
        imagen = ImageOps.exif_transpose(Image.open(f)).convert("RGB")
    modelo = resolver_modelo(diagnostico.modelo)
    if diagnostico.es_v4 and modelo == diagnostico.modelo:
        base, cam = mapa_v4(imagen, diagnostico, clave)
    else:
        from .inference import get_model
        labels = list(getattr(get_model(modelo), "_cafe_labels", LABELS))
        imagen.thumbnail((1024, 1024))
        base, cam = mapa_efficientnet(imagen, modelo, labels.index(clave))
    return _jpeg(base), superponer(base, cam)

# Despliegue gratuito en Hugging Face Spaces (SDK Docker, CPU). Puerto 7860.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 CAFE_V4_TTA=0 \
    DJANGO_HTTPS=1 DJANGO_PROXY=1

# Librerías del sistema que necesita OpenCV (ultralytics)
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 app
WORKDIR /home/app/proyecto

# PyTorch versión CPU (mucho más liviano que la de GPU) y luego el resto
COPY requirements.txt .
RUN pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements.txt gunicorn

COPY --chown=app:app . .
RUN chmod +x despliegue/entrada.sh && chown -R app:app /home/app
USER app

EXPOSE 7860
CMD ["despliegue/entrada.sh"]

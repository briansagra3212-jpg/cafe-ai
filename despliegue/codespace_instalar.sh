#!/bin/bash
# Se ejecuta una sola vez al crear el Codespace (unos 5-8 minutos).
set -e
sudo apt-get update -y && sudo apt-get install -y --no-install-recommends libgl1 libglib2.0-0
pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install --no-cache-dir -r requirements.txt gunicorn

# Generador de Imágenes Promocionales — Parley.la

Motor creativo en Python para generar piezas promocionales multi-formato (`1:1`, `16:9`, `9:16`) con dirección de arte IA (Gemini), generación visual multi-motor (Cloudflare FLUX.1-schnell, DALL-E 3, Gemini Nano Banana y respaldo abierto) y composición editorial con **Safe Zones UI** en Pillow.

## Estructura
- `core/image_generator.py`: Orquestación LLM + generación visual + composición Pillow con branding de Parley.la.
- `config/settings.py`: Rutas, variables de entorno y relaciones de aspecto.
- `assets/logo_parley.png`: Logotipo oficial estampado en las piezas.
- `cli_bot_imagenes.py`: Bot creativo interactivo en Telegram (flujo paso a paso con botones de formato, motor y confirmación).
- `cli_imagenes.py`: Bot creativo directo en Telegram (genera los 3 formatos de inmediato).
- `output/`: Carpeta donde se guardan las piezas generadas.

## Ejecución rápida
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Completar TELEGRAM_IMAGES_TOKEN, GEMINI_API_KEY y CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN
python cli_bot_imagenes.py
```

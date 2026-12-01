# Parley.la AI Challenge

Solución modular en Python con generación de piezas promocionales multi-formato (`1:1`, `16:9`, `9:16`) y asistente de soporte en Telegram conectado a un servidor **Model Context Protocol (MCP)**.

## Estructura
- `core/image_generator.py`: Orquestación LLM + generación visual + composición Pillow (Safe Zones).
- `mcp_server/server.py`: Servidor MCP (`stdio`) con consulta de reglas operativas (`knowledge/parley_demo.json`) y búsqueda indexada en `knowledge/normas-altenar.pdf`.
- `cli_imagenes.py`: Generación de imágenes por CLI.
- `cli_bot_imagenes.py`: Bot creativo en Telegram.
- `cli_soporte.py`: Bot de soporte en Telegram con memoria por usuario y failover Gemini -> Cloudflare Workers AI.

## Ejecución rápida
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install pypdf
copy .env.example .env
# Completar TELEGRAM_TOKEN, GEMINI_API_KEY, CLOUDFLARE_ACCOUNT_ID y CLOUDFLARE_API_TOKEN
python cli_soporte.py
# Parley.la AI Challenge

Repositorio dividido en dos módulos independientes para la operación de **Parley.la**:

- **`bot_soporte_mcp/`**: Bot de atención al cliente en Telegram impulsado por IA (Gemini con failover a Cloudflare Workers AI) y servidor **Model Context Protocol (MCP)** por `stdio`. Incluye base de conocimiento operativa (políticas de Parley.la, reglas de rollover/bonos, normativa Altenar en PDF con caché local, protocolos diferenciados para Casino vs. Deportes/Hipismo/Loterías y manejo de crisis de Juego Responsable), persistencia real de escalamientos en SQLite (`PRL-xxxx`) y enmascarado de PII en consola.
- **`generador_imagenes/`**: Generador de piezas promocionales con branding de Parley.la, **Safe Zones** por formato (`1:1`, `16:9`, `9:16`), cadena de respaldo multi-motor (Cloudflare FLUX.1-schnell, DALL-E 3, Gemini Nano Banana y respaldo abierto/local) y nombres únicos con timestamp (`parley_{formato}_{YYYYMMDD_HHMMSS}_{ms}.png`), operable desde terminal interactiva (`cli_imagenes.py`) o bot de Telegram (`cli_bot_imagenes.py`).

## Estructura del proyecto

```text
parley-ai-challenge/
├── bot_soporte_mcp/
│   ├── config/settings.py
│   ├── knowledge/
│   │   ├── normas-altenar.pdf
│   │   └── parley_demo.json
│   ├── mcp_server/server.py
│   ├── .env.example
│   ├── cli_soporte.py
│   └── requirements.txt
└── generador_imagenes/
    ├── assets/logo_parley.png
    ├── config/settings.py
    ├── core/image_generator.py
    ├── .env.example
    ├── cli_bot_imagenes.py
    ├── cli_imagenes.py
    └── requirements.txt
```

## Requisitos e instalación

Python 3.10+ recomendado. Desde la raíz del repositorio:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1

pip install -r bot_soporte_mcp\requirements.txt
pip install -r generador_imagenes\requirements.txt
```

## Variables de entorno

Copia `.env.example` a `.env` dentro de cada módulo (o un `.env` unificado en la raíz, ya que ambos `config/settings.py` buscan primero en su carpeta y luego en la raíz):

```powershell
copy bot_soporte_mcp\.env.example bot_soporte_mcp\.env
copy generador_imagenes\.env.example generador_imagenes\.env
```

### Variables de `bot_soporte_mcp/.env`
- `TELEGRAM_TOKEN`: Token del bot de soporte en Telegram.
- `GEMINI_API_KEY`: Clave API de Google Gemini (modelo principal).
- `CLOUDFLARE_ACCOUNT_ID`: ID de cuenta de Cloudflare para failover LLM.
- `CLOUDFLARE_API_TOKEN`: Token de Cloudflare Workers AI para failover LLM.

### Variables de `generador_imagenes/.env`
- `TELEGRAM_IMAGES_TOKEN`: Token del bot creativo en Telegram (solo requerido por `cli_bot_imagenes.py`).
- `GEMINI_API_KEY`: Clave API de Google Gemini (dirección de arte y Nano Banana).
- `CLOUDFLARE_ACCOUNT_ID`: ID de cuenta de Cloudflare para FLUX.1-schnell.
- `CLOUDFLARE_API_TOKEN`: Token de Cloudflare Workers AI.
- `OPENAI_API_KEY`: Clave API de OpenAI para DALL-E 3 (opcional).
- `HF_TOKEN`: Token de Hugging Face (opcional).

## Cómo levantar cada módulo

Con el entorno virtual `.venv` activado:

### 1. Bot de soporte al cliente + servidor MCP
```powershell
python bot_soporte_mcp\cli_soporte.py
```
Comandos en Telegram: `/start`, `/ayuda`, `/reset` (reinicia memoria de conversación) y `/limpiar` (borra mensajes del chat y reinicia memoria).

### 2. Generador de imágenes — Modo terminal interactivo (sin Telegram)
```powershell
python generador_imagenes\cli_imagenes.py
```
Solicita prompt, formato (`1` -> `1:1`, `2` -> `16:9`, `3` -> `9:16`, `4` -> `todos`) y titular opcional en bucle continuo hasta escribir `salir` o `exit`. También admite ejecución directa:
```powershell
python generador_imagenes\cli_imagenes.py --prompt "Caracas vs Magallanes hoy" --formato 4
```

### 3. Generador de imágenes — Bot interactivo de Telegram
```powershell
python generador_imagenes\cli_bot_imagenes.py
```
Comandos en Telegram: `/start` y `/help` (muestra instrucciones y guía paso a paso con botones de formato, motor IA y confirmación).

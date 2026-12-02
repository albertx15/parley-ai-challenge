# Parley.la AI Challenge

Repositorio organizado en **dos proyectos independientes**:

1. **[`generador_imagenes/`](./generador_imagenes/)**: Motor de generación de piezas promocionales multi-formato (`1:1`, `16:9`, `9:16`) con composición de marca Parley.la (Safe Zones UI) y bots creativos en Telegram.
2. **[`bot_soporte_mcp/`](./bot_soporte_mcp/)**: Bot de soporte técnico y atención al cliente en Telegram con memoria por usuario, failover `Gemini -> Cloudflare Workers AI` y servidor **Model Context Protocol (MCP)**.

## Uso rápido

Cada carpeta cuenta con su propio `README.md`, `requirements.txt`, `config/settings.py`, `.env.example` y `.gitignore`, por lo que pueden ejecutarse tanto desde este repositorio como de forma completamente separada.

Si ya tienes el entorno virtual `.venv` en la raíz:

```powershell
.venv\Scripts\Activate.ps1

# Proyecto 1: Bot creativo interactivo de imágenes
python generador_imagenes\cli_bot_imagenes.py

# Proyecto 2: Bot de soporte con servidor MCP
python bot_soporte_mcp\cli_soporte.py
```

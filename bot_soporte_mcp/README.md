# Bot de Soporte al Cliente + Servidor MCP — Parley.la

Asistente de soporte técnico y atención al cliente en Telegram con memoria conversacional por usuario, failover automático `Gemini -> Cloudflare Workers AI` y conexión vía `stdio` a un servidor **Model Context Protocol (MCP)** que consulta la base de conocimiento y el reglamento oficial.

## Estructura
- `cli_soporte.py`: Bot de soporte en Telegram y cliente MCP con failover LLM.
- `mcp_server/server.py`: Servidor MCP (`stdio`) con herramientas de consulta de políticas, métodos de pago, búsqueda indexada en `knowledge/normas-altenar.pdf` y escalamiento de tickets.
- `config/settings.py`: Rutas y variables de entorno.
- `knowledge/parley_demo.json`: Base de conocimiento oficial (pagos, cuentas, seguridad y reglas generales).
- `knowledge/normas-altenar.pdf`: Reglamento oficial de Parley VIP (Altenar).

## Ejecución rápida
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Completar TELEGRAM_TOKEN, GEMINI_API_KEY, CLOUDFLARE_ACCOUNT_ID y CLOUDFLARE_API_TOKEN
python cli_soporte.py
```

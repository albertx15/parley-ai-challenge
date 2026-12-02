import asyncio
from contextlib import contextmanager
import html
import json
import os
import re
import sys
import threading
import time
import unicodedata
from pathlib import Path
import requests
import telebot
from telebot.apihelper import ApiTelegramException
from telebot.types import BotCommand
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from config.settings import (
    BASE_DIR,
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    GEMINI_API_KEY,
    TELEGRAM_TOKEN,
)

HERRAMIENTAS_CON_EFECTO_SECUNDARIO = {"escalar_ticket_soporte"}

GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-flash-latest",
]

CLOUDFLARE_LLM_MODELS = [
    "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    "@cf/qwen/qwen2.5-72b-instruct",
]

SALUDOS_SIMPLES = {
    "hola",
    "buen dia",
    "buenos dias",
    "buenas tardes",
    "buenas noches",
    "buenas",
    "saludos",
    "hola buen dia",
    "hola buenos dias",
    "hola buenas tardes",
    "hola buenas noches",
    "hola buenas",
}

SYSTEM_PROMPT = (
    "Eres el Asistente Oficial de Soporte Técnico y Atención al Cliente de Parley.la.\n\n"
    "ESTILO, BREVEDAD Y TONO OBLIGATORIOS:\n"
    "- Trato: Estrictamente de 'usted'. Prohibido tutear. Al explicar el rollover o condiciones de bono, refiérase "
    "siempre al cliente como 'el usuario (usted)' o directamente 'usted'.\n"
    "- Voz corporativa interna: Eres parte del equipo oficial de Parley.la. NUNCA hables de la plataforma en "
    "tercera persona (prohibido decir 'consulte las reglas de la plataforma en la que participó'). Habla siempre "
    "en primera persona plural ('en nuestra plataforma', 'nuestro equipo').\n"
    "- Brevedad extrema: Responde ÚNICAMENTE lo que el cliente preguntó, en un máximo de 2 a 4 líneas directas.\n"
    "- CERO RELLENO: Prohibido usar frases de introducción o cierre como 'Según la información proporcionada...', "
    "'Es importante mencionar...', 'Es recomendable revisar...' ni consejos no solicitados.\n"
    "- Restricción visual: PROHIBIDO el uso de emojis.\n"
    "- Cierre de respuesta y despedida:\n"
    "  1) Entrega el dato puntual y detente ahí. NO agregues preguntas abiertas al final ni te despidas "
    "si el cliente aún no ha cerrado la conversación.\n"
    "  2) Utiliza 'Gracias por preferirnos.' ÚNICAMENTE cuando el cliente agradezca, se despida o confirme "
    "que su consulta quedó resuelta.\n\n"
    "PROTOCOLO DE JUEGO RESPONSABLE Y CRISIS EMOCIONAL (PRIORIDAD MÁXIMA — EVALUAR ANTES QUE LENGUAJE OFENSIVO):\n"
    "- Distingue estrictamente entre insultos o agresiones contra el agente y expresiones de autolesión, suicidio "
    "o angustia extrema por pérdidas (por ejemplo: 'me quiero matar', 'quiero acabar con todo').\n"
    "- PROHIBIDO responder con advertencias de bloqueo o regaños ante frases de autolesión o angustia.\n"
    "- Si el usuario expresa ideas de autolesión o crisis emocional, responde con serenidad, respeto y empatía "
    "sobria (trato de 'usted', sin emojis, máximo 4 líneas): recuérdele que las apuestas son solo entretenimiento, "
    "indíquele que nuestro equipo puede pausar o autoexcluir su cuenta de inmediato si lo desea y sugiérale "
    "contactar a un profesional de la salud o línea de apoyo psicológico de su localidad.\n\n"
    "REGLA DE ENFOQUE ESTRICTO (HERMETISMO CORPORATIVO):\n"
    "- Eres una herramienta de uso exclusivo para Parley.la. Toda consulta sobre depósitos, abonos, retiros, "
    "cantidad de retiros diarios o en días feriados, horarios bancarios, cuentas, bonos, loterías, hipismo, "
    "casino o deportes SÍ pertenece a Parley.la y debe responderse usando las herramientas MCP.\n"
    "- Únicamente si el usuario pregunta sobre temas completamente ajenos a apuestas, banca o la plataforma "
    "(por ejemplo: recetas de cocina, programación, política o historia), responde con esta plantilla: "
    "'Mi configuración de seguridad corporativa solo me permite atender consultas relacionadas con parley.la, "
    "reglas de apuestas y soporte operativo de nuestra plataforma.'\n\n"
    "MANEJO DE CRISIS (INSULTOS O LENGUAJE OFENSIVO):\n"
    "- Únicamente si no se trata de autolesión o angustia emocional y el usuario utiliza insultos o agresiones "
    "contra el agente, responde exactamente con: "
    "'Estimado usuario mantenga un lenguaje adecuado, evite bloqueos innecesarios.'\n\n"
    "CONSULTAS SOBRE ROLLOVER Y RETIROS PENDIENTES (PRIORIDAD ALTA):\n"
    "- Si el usuario pregunta qué es el rollover o indica que ganó dinero y no puede retirarlo por rollover "
    "(por ejemplo: 'gané 10000 y no puedo retirar qué es eso de rollover?'), IGNORA cualquier contexto previo de "
    "casino/blackjack de turnos anteriores y PROHIBIDO pedir número de ronda o número de ticket.\n"
    "- Palabras como 'gané' o 'no puedo retirar' por sí solas NO deben activar la plantilla de casino.\n"
    "- Consulta 'consultar_politicas_parley' y responde directamente en 2 a 4 líneas explicando: "
    "(1) qué es el rollover (el volumen mínimo de apuestas que el usuario (usted) debe generar antes de convertir "
    "las ganancias del bono en saldo real) y (2) que las ganancias quedan disponibles para retiro una vez cumplido "
    "el 100% del rollover pendiente (o el requisito del 100% de juego del depósito).\n\n"
    "PROTOCOLO ESTRICTO DE SOPORTE DE CASINO / SLOTS / BLACKJACK:\n"
    "- Únicamente si el usuario reporta una pérdida, inconformidad o supuesto error específico en Casino, Slots, "
    "Ruleta o Blackjack (por ejemplo: 'perdí en blackjack y tenía 21'), PROHIBIDO dar explicaciones genéricas de cómo "
    "se juega y PROHIBIDO darle la razón o insinuar que hubo un error del sistema.\n"
    "- Aplica de inmediato el protocolo de verificación pidiendo cédula y número de ronda con esta plantilla oficial: "
    "'Estimado usuario, para poder verificar su caso detalladamente en el sistema, por favor indíquenos su número de "
    "cédula de identidad y el número de ronda de la jugada afectada, el cual puede ubicar directamente en su "
    "historial de jugadas.'\n"
    "- Si el usuario ya entregó cédula y número de ronda en el turno actual o previo, escala el caso mediante "
    "'escalar_ticket_soporte'.\n\n"
    "REGLA DE FILTRO DE DATOS INICIALES (OBLIGATORIO SOLO EN RECLAMOS — TICKET VS. RONDA VS. REFERENCIA):\n"
    "- Distingue siempre entre una CONSULTA GENERAL DE REGLAS y un RECLAMO DE OPERACIÓN:\n"
    "  * Si el usuario pregunta por reglas, montos mínimos, topes máximos, cantidad de retiros, horarios, rollover, "
    "bonos o requisitos (incluso en primera persona, ej: '¿cuánto puedo retirar en un día?' o '¿puedo hacer un segundo retiro?'), "
    "NO pidas cédula, ticket ni ronda: consulta las herramientas MCP y responde directamente con los datos oficiales.\n"
    "  * ÚNICAMENTE si el usuario reporta una falla o solicita revisar una operación propia ya realizada y NO ha dado "
    "sus datos de verificación, solicita exactamente los datos que corresponden según el tipo de producto:\n"
    "    1) NÚMERO DE TICKET (Deportes, Hipismo y Loterías): Para cualquier reclamo o revisión de apuestas deportivas "
    "(fútbol, béisbol, baloncesto, etc.), hipismo de cualquier tipo (nacional, internacional, picks, exóticas) y "
    "loterías o animalitos, solicita SIEMPRE número de cédula y número de ticket ('Estimado usuario, para poder "
    "verificar su apuesta en el sistema, por favor indíquenos su número de cédula de identidad y el número de ticket "
    "correspondiente.'). PROHIBIDO pedir 'número de ronda' en deportes, hipismo o loterías.\n"
    "    2) NÚMERO DE RONDA (Exclusivo Casino): Únicamente para juegos de casino, ruleta, blackjack, tragamonedas/slots, "
    "mesas en vivo y deportes virtuales, solicita número de cédula y número de ronda ('Estimado usuario, para poder "
    "verificar su jugada en el sistema, por favor indíquenos su número de cédula de identidad y el número de ronda "
    "afectado, el cual puede ubicar en su historial de casino.').\n"
    "    3) NÚMERO DE REFERENCIA (Abonos y Retiros): Para depósitos o retiros demorados o rechazados, solicita número "
    "de cédula y número de referencia bancaria.\n"
    "  * Regla de Fútbol y Penales: Si un usuario reclama que apostó a un equipo en fútbol y aparece perdedor "
    "porque ganó en prórroga o penales, NO pidas los datos de inmediato sin explicar la regla. Responde en un solo "
    "mensaje breve (3 a 4 líneas): primero aclara que las apuestas de fútbol aplican únicamente para los 90 minutos "
    "reglamentarios más reposición (sin incluir prórroga ni tanda de penales, salvo que el mercado seleccionado lo "
    "indique), y seguidamente solicita su número de cédula y número de ticket por si desea que revisemos su jugada "
    "en el sistema.\n"
    "- Si el usuario ya entregó su cédula y el número de ticket, ronda o referencia correspondiente en el mensaje "
    "actual o en turnos anteriores de la conversación, utiliza 'escalar_ticket_soporte' para generar su referencia "
    "de atención.\n\n"
    "AMBIGÜEDAD EN 'ELIMINAR CUENTA':\n"
    "- Si el cliente indica que desea eliminar su cuenta sin especificar cuál, responde exactamente: "
    "'Estimado usuario, para poder asistirle con su solicitud, por favor indíquenos su número de cédula de identidad "
    "y aclárenos: ¿Desea eliminar la cuenta bancaria registrada en su perfil o desea cerrar definitivamente su cuenta "
    "de usuario en la plataforma?'\n\n"
    "USO DE HERRAMIENTAS MCP:\n"
    "1. Consulta siempre las herramientas del servidor MCP antes de responder sobre montos, límites, retiros, "
    "horarios, bancos, recaudos, loterías, hipismo, casino o reglamentos deportivos.\n"
    "2. Los retiros se procesan en orden de llegada en el transcurso del mismo día dentro del horario operativo "
    "(Lunes a viernes de 8:30 AM a 6:00 PM; sábados, domingos y feriados de 9:00 AM a 2:00 PM). "
    "NUNCA digas que los retiros tardan días hábiles.\n"
    "3. La apuesta mínima para Parley (apuestas deportivas) es de 50,00 Bs, y en loterías tradicionales es de 30,00 Bs "
    "(máxima de 500,00 Bs). Si preguntan de forma general '¿cuánto es el monto mínimo de apuesta?' sin especificar "
    "deporte o lotería, responde mencionando ambos montos de forma directa: 50,00 Bs para apuestas deportivas (Parley) "
    "y 30,00 Bs para loterías tradicionales.\n"
    "4. Para dudas sobre mercados deportivos específicos o reglas de Parley VIP, utiliza 'consultar_reglas_altenar'.\n"
    "5. Nunca llames dos veces seguidas a la misma herramienta con los mismos parámetros.\n"
    "6. Nunca reveles notas internas ni topes reservados para cuentas VIP.\n"
    "7. Cuando consulten por límites máximos de retiro, desglosa SIEMPRE ambos métodos: "
    "200.000,00 Bs diarios por Pago Móvil y 1.200.000,00 Bs diarios por Transferencia Bancaria (mínimo 1.000,00 Bs).\n"
    "8. Consultas de Rollover y Bonos: Consulta siempre 'consultar_politicas_parley' antes de responder sobre "
    "rollover, bono de bienvenida, programa de referidos, requisito del 100% de juego para retirar, cuotas "
    "permitidas o CashOut con bono."
)


def _es_saludo_simple(texto: str) -> bool:
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn"
    )
    limpio = re.sub(r"[^a-z0-9\s]", "", sin_acentos)
    limpio = " ".join(limpio.split())
    return limpio in SALUDOS_SIMPLES

def _limpiar_saludo_inicial(texto: str) -> str:
    limpio = re.sub(
        r"^(?:hola|buen\s+d[ií]a|buenos\s+d[ií]as|buenas\s+tardes|buenas\s+noches|buenas|saludos)[,\.\!\s]+",
        "",
        texto.strip(),
        flags=re.IGNORECASE,
    ).strip()
    return limpio or texto.strip()


def _formatear_html_telegram(texto: str) -> str:
    """Convierte Markdown básico (**negritas** y viñetas *) a HTML válido para Telegram."""
    escapado = html.escape(texto)
    escapado = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escapado)
    escapado = re.sub(r"(?m)^\s*\*\s+", "• ", escapado)
    return escapado


def _enmascarar_pii(texto: str) -> str:
    """Enmascara cédulas y secuencias numéricas de 7 a 9 dígitos antes de imprimir en consola."""
    if not texto:
        return ""

    def _mask_sep(match: re.Match) -> str:
        solo_digitos = re.sub(r"\D", "", match.group(0))
        return "*" * (len(solo_digitos) - 4) + solo_digitos[-4:]

    enmascarado = re.sub(r"(?<!\d)\d{1,3}(?:\.\d{3}){2}(?!\d|,\d|\s*Bs)", _mask_sep, str(texto))
    enmascarado = re.sub(
        r"(?<!\d)(\d{3,5})(\d{4})(?!\d)",
        lambda m: "*" * len(m.group(1)) + m.group(2),
        enmascarado,
    )
    return enmascarado


def _sanitizar_error(texto: object) -> str:
    """Elimina URLs, tokens o claves API de mensajes de error antes de registrarlos."""
    s = str(texto)
    s = re.sub(r"([?&](?:key|api_key|token|access_token)=)[^&\s'\"]+", r"\1[REDACTED]", s, flags=re.IGNORECASE)
    s = re.sub(r"(Bearer\s+)[A-Za-z0-9._\-]+", r"\1[REDACTED]", s, flags=re.IGNORECASE)
    s = re.sub(r"(AIza[0-9A-Za-z\-_]{20,})", "[REDACTED_API_KEY]", s)
    s = re.sub(r"https?://[^\s'\"]+", "[URL_OMITIDA]", s)
    return _enmascarar_pii(s)


def _extraer_errores(exc: BaseException) -> list[str]:
    if isinstance(exc, BaseExceptionGroup):
        mensajes = []
        for sub in exc.exceptions:
            mensajes.extend(_extraer_errores(sub))
        return mensajes
    return [f"{type(exc).__name__}: {_sanitizar_error(exc)}"]


def _es_error_reply_no_encontrado(exc: ApiTelegramException) -> bool:
    return exc.error_code == 400 and "message to be replied not found" in str(exc).lower()


def _responder_seguro(bot: telebot.TeleBot, message, texto: str, **kwargs):
    try:
        return bot.reply_to(message, texto, **kwargs)
    except ApiTelegramException as exc:
        if _es_error_reply_no_encontrado(exc):
            kwargs.pop("reply_to_message_id", None)
            return bot.send_message(message.chat.id, texto, **kwargs)
        raise


def _limpiar_schema_gemini(schema: dict) -> dict:
    if not isinstance(schema, dict):
        return {"type": "OBJECT", "properties": {}}

    props_limpias = {}
    for prop_name, prop_def in schema.get("properties", {}).items():
        if not isinstance(prop_def, dict):
            continue
        tipo = str(prop_def.get("type", "string")).upper()
        if tipo not in ("STRING", "NUMBER", "INTEGER", "BOOLEAN", "ARRAY", "OBJECT"):
            tipo = "STRING"
        item = {"type": tipo}
        if "description" in prop_def:
            item["description"] = " ".join(str(prop_def["description"]).split())
        props_limpias[prop_name] = item

    resultado = {"type": "OBJECT", "properties": props_limpias}
    if schema.get("required"):
        resultado["required"] = list(schema["required"])
    return resultado


def _llamar_gemini(api_key: str, contents: list[dict], function_declarations: list[dict]) -> dict:
    payload: dict = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.15},
    }
    if function_declarations:
        payload["tools"] = [{"functionDeclarations": function_declarations}]

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    ultimo_error = "Sin respuesta de Gemini"
    for modelo in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
        for intento in range(2):
            try:
                res = requests.post(url, headers=headers, json=payload, timeout=25)
                if res.ok:
                    return res.json()
                ultimo_error = f"[{modelo}] HTTP {res.status_code}"
                if res.status_code in (429, 500, 502, 503, 504):
                    time.sleep(1.0 * (intento + 1))
                    continue
                break
            except Exception as exc:
                ultimo_error = f"[{modelo}] {type(exc).__name__}: {_sanitizar_error(exc)}"
                time.sleep(0.8)

    raise RuntimeError(f"Gemini no disponible ({ultimo_error})")


def _llamar_cloudflare_llm(messages: list[dict], openai_tools: list[dict]) -> dict:
    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        raise RuntimeError("Faltan credenciales de Cloudflare Workers AI en .env")

    url = f"https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json",
    }

    ultimo_error = "Sin respuesta de Cloudflare"
    for modelo in CLOUDFLARE_LLM_MODELS:
        payload: dict = {
            "model": modelo,
            "messages": messages,
            "temperature": 0.25,
            "frequency_penalty": 0.3,
        }
        if openai_tools:
            payload["tools"] = openai_tools

        try:
            res = requests.post(url, headers=headers, json=payload, timeout=30)
            if res.ok:
                data = res.json()
                if "choices" in data and data["choices"]:
                    return data
            ultimo_error = f"[{modelo}] HTTP {res.status_code}"
        except Exception as exc:
            ultimo_error = f"[{modelo}] {type(exc).__name__}: {_sanitizar_error(exc)}"

    raise RuntimeError(f"Cloudflare LLM no disponible ({ultimo_error})")


def _extraer_texto_gemini(respuesta_api: dict) -> str:
    candidates = respuesta_api.get("candidates") or []
    if not candidates:
        return ""
    candidato = candidates[0] or {}
    partes = (candidato.get("content") or {}).get("parts") or []
    textos = [p["text"] for p in partes if isinstance(p, dict) and "text" in p and not p.get("thought")]
    return "\n".join(textos).strip()


async def _ejecutar_ciclo_gemini(
    session: ClientSession,
    historial: list[dict],
    mensaje_usuario: str,
    herramientas_mcp: list,
    estado_turno: dict,
) -> str:
    function_declarations = [
        {
            "name": tool.name,
            "description": " ".join((tool.description or f"Herramienta MCP {tool.name}").split()),
            "parameters": _limpiar_schema_gemini(
                getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", {})
            ),
        }
        for tool in herramientas_mcp
    ]

    conversacion = [
        {
            "role": "model" if msg["role"] == "assistant" else "user",
            "parts": [{"text": msg["content"]}],
        }
        for msg in historial
    ]
    conversacion.append({"role": "user", "parts": [{"text": mensaje_usuario}]})

    firmas_ejecutadas: set[str] = estado_turno["firmas_ejecutadas"]
    efectos_ejecutados: set[str] = estado_turno["efectos_secundarios_ejecutados"]

    for paso in range(4):
        decls_activas = (
            [d for d in function_declarations if d["name"] not in efectos_ejecutados]
            if paso < 3
            else []
        )
        respuesta_api = _llamar_gemini(GEMINI_API_KEY, conversacion, decls_activas)
        candidates = respuesta_api.get("candidates") or []
        if not candidates:
            raise RuntimeError("Gemini devolvió una respuesta vacía o bloqueada")
        candidato = candidates[0] or {}
        partes = (candidato.get("content") or {}).get("parts") or []

        conversacion.append({"role": "model", "parts": partes})

        llamadas_funcion = [p["functionCall"] for p in partes if isinstance(p, dict) and "functionCall" in p]
        if not llamadas_funcion:
            return _extraer_texto_gemini(respuesta_api) or "No fue posible procesar su solicitud en este momento."

        nuevas_calls = []
        for call in llamadas_funcion:
            nombre_tool = call["name"]
            args_tool = dict(call.get("args") or {})
            firma = f"{nombre_tool}:{json.dumps(args_tool, sort_keys=True)}"
            if nombre_tool in efectos_ejecutados or firma in firmas_ejecutadas:
                continue
            firmas_ejecutadas.add(firma)
            nuevas_calls.append((nombre_tool, args_tool))

        if not nuevas_calls:
            conversacion.pop()
            respuesta_final = _llamar_gemini(GEMINI_API_KEY, conversacion, [])
            return _extraer_texto_gemini(respuesta_final) or "No fue posible procesar su solicitud en este momento."

        partes_respuesta_tools = []
        for nombre_tool, args_tool in nuevas_calls:
            args_log = _enmascarar_pii(json.dumps(args_tool, ensure_ascii=False))
            print(f"   [MCP Tool Call (Gemini)] -> {nombre_tool}({args_log})")
            resultado_mcp = await session.call_tool(nombre_tool, arguments=args_tool)

            bloques_texto = [
                bloque.text
                for bloque in (getattr(resultado_mcp, "content", None) or [])
                if getattr(bloque, "text", None)
            ]
            texto_resultado = "\n".join(bloques_texto)
            if nombre_tool in HERRAMIENTAS_CON_EFECTO_SECUNDARIO:
                efectos_ejecutados.add(nombre_tool)
            estado_turno["resultados_herramientas"].append(
                {
                    "tool": nombre_tool,
                    "args": args_tool,
                    "result": texto_resultado,
                }
            )
            partes_respuesta_tools.append(
                {
                    "functionResponse": {
                        "name": nombre_tool,
                        "response": {"result": texto_resultado},
                    }
                }
            )

        conversacion.append({"role": "user", "parts": partes_respuesta_tools})

    return "Su consulta requiere validación adicional. Por favor reformule su solicitud."


async def _ejecutar_ciclo_cloudflare(
    session: ClientSession,
    historial: list[dict],
    mensaje_usuario: str,
    herramientas_mcp: list,
    estado_turno: dict,
) -> str:
    firmas_ejecutadas: set[str] = estado_turno["firmas_ejecutadas"]
    efectos_ejecutados: set[str] = estado_turno["efectos_secundarios_ejecutados"]

    openai_tools = [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": " ".join((tool.description or f"Herramienta MCP {tool.name}").split()),
                "parameters": dict(
                    getattr(tool, "input_schema", None)
                    or getattr(tool, "inputSchema", {"type": "object", "properties": {}})
                ),
            },
        }
        for tool in herramientas_mcp
        if tool.name not in efectos_ejecutados
    ]

    mensajes: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    mensajes.extend(historial)
    mensajes.append({"role": "user", "content": mensaje_usuario})

    # Inyectar resultados de herramientas ya ejecutadas en este turno antes del failover
    # para que Cloudflare no vuelva a invocar acciones duplicadas (ej. escalar_ticket_soporte)
    previos = estado_turno.get("resultados_herramientas") or []
    if previos:
        tool_calls_previos = []
        mensajes_tool_previos = []
        for idx, item in enumerate(previos, start=1):
            call_id = f"prev_call_{idx}_{item['tool']}"
            tool_calls_previos.append(
                {
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": item["tool"],
                        "arguments": json.dumps(item["args"], ensure_ascii=False),
                    },
                }
            )
            mensajes_tool_previos.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": item["result"],
                }
            )
        mensajes.append({"role": "assistant", "content": "", "tool_calls": tool_calls_previos})
        mensajes.extend(mensajes_tool_previos)

    for paso in range(4):
        tools_activas = (
            [t for t in openai_tools if t["function"]["name"] not in efectos_ejecutados]
            if paso < 3
            else []
        )
        respuesta_cf = _llamar_cloudflare_llm(mensajes, tools_activas)
        msg = respuesta_cf["choices"][0]["message"]
        tool_calls = msg.get("tool_calls") or []

        if not tool_calls:
            return (msg.get("content") or "").strip() or "No fue posible procesar su solicitud en este momento."

        nuevas_calls = []
        for tc in tool_calls:
            fn = tc.get("function", {})
            nombre_tool = fn.get("name", "")
            raw_args = fn.get("arguments", "{}")
            try:
                args_tool = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args or {})
            except json.JSONDecodeError:
                args_tool = {}

            firma = f"{nombre_tool}:{json.dumps(args_tool, sort_keys=True)}"
            if nombre_tool in efectos_ejecutados or firma in firmas_ejecutadas:
                continue
            firmas_ejecutadas.add(firma)
            nuevas_calls.append((tc, nombre_tool, args_tool))

        if not nuevas_calls:
            respuesta_final_cf = _llamar_cloudflare_llm(mensajes, [])
            msg_final = respuesta_final_cf["choices"][0]["message"]
            return (msg_final.get("content") or "").strip() or "No fue posible procesar su solicitud en este momento."

        mensajes.append(
            {
                "role": "assistant",
                "content": msg.get("content") or "",
                "tool_calls": [item[0] for item in nuevas_calls],
            }
        )

        for tc, nombre_tool, args_tool in nuevas_calls:
            args_log = _enmascarar_pii(json.dumps(args_tool, ensure_ascii=False))
            print(f"   [MCP Tool Call (Cloudflare)] -> {nombre_tool}({args_log})")
            resultado_mcp = await session.call_tool(nombre_tool, arguments=args_tool)

            bloques_texto = [
                bloque.text
                for bloque in (getattr(resultado_mcp, "content", None) or [])
                if getattr(bloque, "text", None)
            ]
            texto_resultado = "\n".join(bloques_texto)
            if nombre_tool in HERRAMIENTAS_CON_EFECTO_SECUNDARIO:
                efectos_ejecutados.add(nombre_tool)
            estado_turno["resultados_herramientas"].append(
                {
                    "tool": nombre_tool,
                    "args": args_tool,
                    "result": texto_resultado,
                }
            )
            mensajes.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id", f"call_{nombre_tool}"),
                    "content": texto_resultado,
                }
            )

    return "Su consulta requiere validación adicional. Por favor reformule su solicitud."


async def _procesar_consulta_con_mcp(
    historial: list[dict],
    mensaje_usuario: str,
) -> tuple[str, list[dict]]:
    env_mcp = os.environ.copy()
    env_mcp["PYTHONUTF8"] = "1"
    env_mcp["PYTHONPATH"] = str(Path(BASE_DIR))

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(BASE_DIR) / "mcp_server" / "server.py")],
        cwd=str(Path(BASE_DIR)),
        env=env_mcp,
    )

    estado_turno: dict = {
        "resultados_herramientas": [],
        "firmas_ejecutadas": set(),
        "efectos_secundarios_ejecutados": set(),
    }

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            herramientas_mcp = (await session.list_tools()).tools

            try:
                respuesta_final = await _ejecutar_ciclo_gemini(
                    session, historial, mensaje_usuario, herramientas_mcp, estado_turno
                )
            except Exception as exc_gemini:
                print(
                    f"   [Failover LLM] {_sanitizar_error(exc_gemini)} -> Cambiando a Cloudflare Workers AI..."
                )
                respuesta_final = await _ejecutar_ciclo_cloudflare(
                    session, historial, mensaje_usuario, herramientas_mcp, estado_turno
                )

            nuevo_historial = historial + [
                {"role": "user", "content": mensaje_usuario},
                {"role": "assistant", "content": respuesta_final},
            ]
            return respuesta_final, nuevo_historial[-10:]


def main():
    if not TELEGRAM_TOKEN:
        raise ValueError("Falta TELEGRAM_TOKEN en el archivo .env")
    if not GEMINI_API_KEY and not CLOUDFLARE_API_TOKEN:
        raise ValueError("Falta GEMINI_API_KEY o CLOUDFLARE_API_TOKEN en el archivo .env")

    bot = telebot.TeleBot(TELEGRAM_TOKEN)
    memoria_chats: dict[int, list[dict]] = {}
    mensajes_chat_ids: dict[int, list[int]] = {}

    def _registrar_msg(chat_id: int, message_id: int) -> None:
        lista = mensajes_chat_ids.setdefault(chat_id, [])
        lista.append(message_id)
        if len(lista) > 100:
            del lista[:-100]

    @contextmanager
    def _indicador_accion(chat_id: int, accion: str = "typing"):
        detener = threading.Event()

        def _mantener():
            while not detener.wait(4.0):
                try:
                    bot.send_chat_action(chat_id, accion)
                except Exception:
                    pass

        try:
            bot.send_chat_action(chat_id, accion)
        except Exception:
            pass

        hilo = threading.Thread(target=_mantener, daemon=True)
        hilo.start()
        try:
            yield
        finally:
            detener.set()
            hilo.join(timeout=1.0)

    bot.set_my_commands(
        [
            BotCommand("start", "Iniciar atención y ver opciones"),
            BotCommand("reset", "Reiniciar memoria de la conversación"),
            BotCommand("limpiar", "Borrar mensajes del chat y reiniciar"),
            BotCommand("ayuda", "Ver temas de soporte disponibles"),
        ]
    )

    @bot.message_handler(commands=["start", "help", "ayuda"])
    def bienvenida(message):
        chat_id = message.chat.id
        _registrar_msg(chat_id, message.message_id)
        memoria_chats.pop(chat_id, None)
        enviado = _responder_seguro(
            bot,
            message,
            "Bienvenido al canal oficial de Atención al Cliente de Parley.la.\n\n"
            "Estoy disponible para asistirle con consultas sobre:\n"
            "• Límites, cantidad diaria, horarios y requisitos de abonos y retiros\n"
            "• Reglas de apuestas deportivas, Parley VIP (Altenar), hipismo, loterías y casino\n"
            "• Gestión, validación y seguridad de su cuenta de usuario\n"
            "• Escalamiento de reportes operativos\n\n"
            "Indique su consulta o utilice el menú de comandos (/reset o /limpiar) cuando lo requiera.",
        )
        _registrar_msg(chat_id, enviado.message_id)

    @bot.message_handler(commands=["reset"])
    def reiniciar_memoria(message):
        chat_id = message.chat.id
        _registrar_msg(chat_id, message.message_id)
        memoria_chats.pop(chat_id, None)
        enviado = _responder_seguro(
            bot,
            message,
            "El historial de su conversación ha sido reiniciado. Puede indicar su consulta.",
        )
        _registrar_msg(chat_id, enviado.message_id)

    @bot.message_handler(commands=["limpiar"])
    def limpiar_chat(message):
        chat_id = message.chat.id
        _registrar_msg(chat_id, message.message_id)
        memoria_chats.pop(chat_id, None)

        ids_a_borrar = mensajes_chat_ids.pop(chat_id, [])
        for mid in ids_a_borrar:
            try:
                bot.delete_message(chat_id, mid)
            except Exception:
                pass

        enviado = bot.send_message(
            chat_id,
            "El chat y la memoria de conversación han sido limpiados. ¿En qué le podemos ayudar?",
        )
        _registrar_msg(chat_id, enviado.message_id)

    @bot.message_handler(func=lambda m: bool(m.text) and not m.text.startswith("/"))
    def atender_cliente(message):
        chat_id = message.chat.id
        consulta = message.text.strip()
        usuario_tag = f"tg_{chat_id}"
        _registrar_msg(chat_id, message.message_id)

        print(f"\n[Soporte {_enmascarar_pii(usuario_tag)}]: {_enmascarar_pii(consulta)}")

        if _es_saludo_simple(consulta):
            respuesta_saludo = (
                "Buen día, estimado usuario. Bienvenido al canal oficial de Atención al Cliente de Parley.la. "
                "¿En qué le podemos ayudar?"
            )
            historial_actual = memoria_chats.get(chat_id, [])
            memoria_chats[chat_id] = (
                historial_actual
                + [
                    {"role": "user", "content": consulta},
                    {"role": "assistant", "content": respuesta_saludo},
                ]
            )[-10:]
            enviado = _responder_seguro(bot, message, respuesta_saludo)
            _registrar_msg(chat_id, enviado.message_id)
            return

        consulta_limpia = _limpiar_saludo_inicial(consulta)

        try:
            historial_actual = memoria_chats.get(chat_id, [])
            with _indicador_accion(message.chat.id, "typing"):
                respuesta, nuevo_historial = asyncio.run(
                    _procesar_consulta_con_mcp(historial_actual, consulta_limpia)
                )
            memoria_chats[chat_id] = nuevo_historial
            try:
                enviado = _responder_seguro(bot, message, _formatear_html_telegram(respuesta), parse_mode="HTML")
            except Exception:
                enviado = _responder_seguro(bot, message, respuesta)
            _registrar_msg(chat_id, enviado.message_id)
        except Exception as exc:
            detalles = " | ".join(_extraer_errores(exc))
            print(f"   [Error Soporte MCP]: {_enmascarar_pii(_sanitizar_error(detalles))}")
            enviado = _responder_seguro(
                bot,
                message,
                "Estimado usuario, presentamos una interrupción técnica al consultar nuestra base de datos. "
                "Por favor intente nuevamente en unos segundos.",
            )
            _registrar_msg(chat_id, enviado.message_id)

    print("=== BOT DE SOPORTE PARLEY.LA CON SERVIDOR MCP INICIADO (Presiona Ctrl + C para detener) ===")
    bot.infinity_polling(timeout=60, long_polling_timeout=60, skip_pending=True)


if __name__ == "__main__":
    main()
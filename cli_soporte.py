import asyncio
import html
import json
import os
import re
import sys
import time
import traceback
import unicodedata
from pathlib import Path
import requests
import telebot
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

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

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
    "- Trato: Estrictamente de 'usted'. Prohibido tutear.\n"
    "- Brevedad extrema: Responde ÚNICAMENTE lo que el cliente preguntó, en un máximo de 2 a 4 líneas directas.\n"
    "- CERO RELLENO: Prohibido usar frases de introducción o cierre como 'Según la información proporcionada...', "
    "'Es importante mencionar...', 'Es recomendable revisar...' ni consejos no solicitados.\n"
    "- Restricción visual: PROHIBIDO el uso de emojis.\n"
    "- Cierre de respuesta y despedida:\n"
    "  1) Entrega el dato puntual y detente ahí. NO agregues preguntas abiertas al final ni te despidas "
    "si el cliente aún no ha cerrado la conversación.\n"
    "  2) Utiliza 'Gracias por preferirnos.' ÚNICAMENTE cuando el cliente agradezca, se despida o confirme "
    "que su consulta quedó resuelta.\n\n"
    "REGLA DE ENFOQUE ESTRICTO (HERMETISMO CORPORATIVO):\n"
    "- Eres una herramienta de uso exclusivo para Parley.la. Toda consulta sobre depósitos, abonos, retiros, "
    "cantidad de retiros diarios o en días feriados, horarios bancarios, cuentas, bonos, loterías, hipismo, "
    "casino o deportes SÍ pertenece a Parley.la y debe responderse usando las herramientas MCP.\n"
    "- Únicamente si el usuario pregunta sobre temas completamente ajenos a apuestas, banca o la plataforma "
    "(por ejemplo: recetas de cocina, programación, política o historia), responde con esta plantilla: "
    "'Mi configuración de seguridad corporativa solo me permite atender consultas relacionadas con parley.la, "
    "reglas de apuestas y soporte operativo de la plataforma.'\n\n"
    "MANEJO DE CRISIS (INSULTOS O LENGUAJE OFENSIVO):\n"
    "- Si el usuario utiliza insultos o lenguaje ofensivo, responde exactamente con: "
    "'Estimado usuario mantenga un lenguaje adecuado, evite bloqueos innecesarios.'\n\n"
    "REGLA DE FILTRO DE DATOS INICIALES (OBLIGATORIO SOLO EN RECLAMOS):\n"
    "- Distingue siempre entre una CONSULTA GENERAL DE REGLAS y un RECLAMO DE OPERACIÓN:\n"
    "  * Si el usuario pregunta por reglas, montos mínimos, topes máximos, cantidad de retiros, horarios o "
    "requisitos (incluso en primera persona, ej: '¿cuánto puedo retirar en un día?' o '¿puedo hacer un segundo retiro?'), "
    "NO pidas cédula ni ticket: consulta las herramientas MCP y responde directamente con los datos oficiales.\n"
    "  * ÚNICAMENTE si el usuario reporta una falla o solicita revisar una operación propia ya realizada "
    "(ej: ticket no pagado, ronda no cargada, abono rechazado o retiro demorado) y NO ha dado su cédula "
    "ni número de ticket, ronda o referencia bancaria, solicita esos datos con esta plantilla: "
    "'Estimado usuario, para poder verificar su caso detalladamente en el sistema y brindarle una respuesta precisa, "
    "por favor indíquenos su número de cédula de identidad y el número de ticket, ronda o referencia correspondiente.'\n"
    "- Si el usuario ya entregó su cédula y ticket/referencia en el mensaje actual o en turnos anteriores de la "
    "conversación, utiliza 'escalar_ticket_soporte' para generar su referencia de atención.\n\n"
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
    "3. La apuesta mínima para Parley (apuestas deportivas) es de 50,00 Bs, y en loterías tradicionales es de 30,00 Bs (máxima de 500,00 Bs).\n"
    "4. Para dudas sobre mercados deportivos específicos o reglas de Parley VIP, utiliza 'consultar_reglas_altenar'.\n"
    "5. Nunca llames dos veces seguidas a la misma herramienta con los mismos parámetros.\n"
    "6. Nunca reveles notas internas ni topes reservados para cuentas VIP.\n"
    "7. Cuando consulten por límites máximos de retiro, desglosa SIEMPRE ambos métodos: "
    "200.000,00 Bs diarios por Pago Móvil y 1.200.000,00 Bs diarios por Transferencia Bancaria (mínimo 1.000,00 Bs)."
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


def _extraer_errores(exc: BaseException) -> list[str]:
    if isinstance(exc, BaseExceptionGroup):
        mensajes = []
        for sub in exc.exceptions:
            mensajes.extend(_extraer_errores(sub))
        return mensajes
    return [f"{type(exc).__name__}: {exc}"]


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

    ultimo_error = "Sin respuesta de Gemini"
    for modelo in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={api_key}"
        for intento in range(2):
            try:
                res = requests.post(url, json=payload, timeout=25)
                if res.ok:
                    return res.json()
                ultimo_error = f"[{modelo}] HTTP {res.status_code}"
                if res.status_code in (429, 500, 502, 503, 504):
                    time.sleep(1.0 * (intento + 1))
                    continue
                break
            except Exception as exc:
                ultimo_error = f"[{modelo}] {exc}"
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
            ultimo_error = f"[{modelo}] HTTP {res.status_code}: {res.text[:160]}"
        except Exception as exc:
            ultimo_error = f"[{modelo}] {exc}"

    raise RuntimeError(f"Cloudflare LLM no disponible ({ultimo_error})")


def _extraer_texto_gemini(respuesta_api: dict) -> str:
    candidato = respuesta_api.get("candidates", [{}])[0]
    partes = candidato.get("content", {}).get("parts", [])
    textos = [p["text"] for p in partes if "text" in p and not p.get("thought")]
    return "\n".join(textos).strip()


async def _ejecutar_ciclo_gemini(
    session: ClientSession,
    historial: list[dict],
    mensaje_usuario: str,
    herramientas_mcp: list,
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

    llamadas_ejecutadas: set[str] = set()

    for paso in range(4):
        decls_activas = function_declarations if paso < 3 else []
        respuesta_api = _llamar_gemini(GEMINI_API_KEY, conversacion, decls_activas)
        candidato = respuesta_api.get("candidates", [{}])[0]
        partes = candidato.get("content", {}).get("parts", [])

        conversacion.append({"role": "model", "parts": partes})

        llamadas_funcion = [p["functionCall"] for p in partes if "functionCall" in p]
        if not llamadas_funcion:
            return _extraer_texto_gemini(respuesta_api) or "No fue posible procesar su solicitud en este momento."

        nuevas_calls = []
        for call in llamadas_funcion:
            nombre_tool = call["name"]
            args_tool = dict(call.get("args") or {})
            firma = f"{nombre_tool}:{json.dumps(args_tool, sort_keys=True)}"
            if firma not in llamadas_ejecutadas:
                llamadas_ejecutadas.add(firma)
                nuevas_calls.append((nombre_tool, args_tool))

        if not nuevas_calls:
            conversacion.pop()
            respuesta_final = _llamar_gemini(GEMINI_API_KEY, conversacion, [])
            return _extraer_texto_gemini(respuesta_final) or "No fue posible procesar su solicitud en este momento."

        partes_respuesta_tools = []
        for nombre_tool, args_tool in nuevas_calls:
            print(f"   [MCP Tool Call (Gemini)] -> {nombre_tool}({json.dumps(args_tool, ensure_ascii=False)})")
            resultado_mcp = await session.call_tool(nombre_tool, arguments=args_tool)

            bloques_texto = [
                bloque.text
                for bloque in (getattr(resultado_mcp, "content", None) or [])
                if getattr(bloque, "text", None)
            ]
            partes_respuesta_tools.append(
                {
                    "functionResponse": {
                        "name": nombre_tool,
                        "response": {"result": "\n".join(bloques_texto)},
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
) -> str:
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
    ]

    mensajes = [{"role": "system", "content": SYSTEM_PROMPT}]
    mensajes.extend(historial)
    mensajes.append({"role": "user", "content": mensaje_usuario})

    llamadas_ejecutadas: set[str] = set()

    for paso in range(4):
        tools_activas = openai_tools if paso < 3 else []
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
            if firma not in llamadas_ejecutadas:
                llamadas_ejecutadas.add(firma)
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
            print(f"   [MCP Tool Call (Cloudflare)] -> {nombre_tool}({json.dumps(args_tool, ensure_ascii=False)})")
            resultado_mcp = await session.call_tool(nombre_tool, arguments=args_tool)

            bloques_texto = [
                bloque.text
                for bloque in (getattr(resultado_mcp, "content", None) or [])
                if getattr(bloque, "text", None)
            ]
            mensajes.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id", f"call_{nombre_tool}"),
                    "content": "\n".join(bloques_texto),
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

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            herramientas_mcp = (await session.list_tools()).tools

            try:
                respuesta_final = await _ejecutar_ciclo_gemini(
                    session, historial, mensaje_usuario, herramientas_mcp
                )
            except Exception as exc_gemini:
                print(f"   [Failover LLM] {exc_gemini} -> Cambiando a Cloudflare Workers AI...")
                respuesta_final = await _ejecutar_ciclo_cloudflare(
                    session, historial, mensaje_usuario, herramientas_mcp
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
        enviado = bot.reply_to(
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
        enviado = bot.reply_to(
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

        print(f"\n[Soporte {usuario_tag}]: {consulta}")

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
            enviado = bot.reply_to(message, respuesta_saludo)
            _registrar_msg(chat_id, enviado.message_id)
            return

        bot.send_chat_action(chat_id, "typing")

        consulta_limpia = _limpiar_saludo_inicial(consulta)

        try:
            historial_actual = memoria_chats.get(chat_id, [])
            respuesta, nuevo_historial = asyncio.run(
                _procesar_consulta_con_mcp(historial_actual, consulta_limpia)
            )
            memoria_chats[chat_id] = nuevo_historial
            try:
                enviado = bot.reply_to(message, _formatear_html_telegram(respuesta), parse_mode="HTML")
            except Exception:
                enviado = bot.reply_to(message, respuesta)
            _registrar_msg(chat_id, enviado.message_id)
        except BaseException as exc:
            detalles = " | ".join(_extraer_errores(exc))
            print(f"   [Error Soporte MCP]: {detalles}")
            traceback.print_exc()
            enviado = bot.reply_to(
                message,
                "Estimado usuario, presentamos una interrupción técnica al consultar nuestra base de datos. "
                "Por favor intente nuevamente en unos segundos.",
            )
            _registrar_msg(chat_id, enviado.message_id)

    print("=== BOT DE SOPORTE PARLEY.LA CON SERVIDOR MCP INICIADO (Presiona Ctrl + C para detener) ===")
    bot.infinity_polling(timeout=60, long_polling_timeout=60)


if __name__ == "__main__":
    main()
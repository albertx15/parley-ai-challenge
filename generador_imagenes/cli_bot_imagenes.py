from contextlib import contextmanager
import threading
import telebot
from telebot import types
from telebot.apihelper import ApiTelegramException
from config.settings import (
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    GEMINI_API_KEY,
    HF_TOKEN,
    OPENAI_API_KEY,
    TELEGRAM_IMAGES_TOKEN,
)
from core.image_generator import PromoImageGenerator, _sanitizar_error

ETIQUETAS_MOTORES = {
    "cloudflare": "Cloudflare FLUX.1-schnell (Activo)",
    "gemini": "Gemini Nano Banana",
    "dalle": "OpenAI DALL-E 3",
    "auto": "Automático (Failover inteligente)",
}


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


def _enviar_foto_segura(bot: telebot.TeleBot, chat_id: int, ruta_archivo: str, caption: str = "", **kwargs):
    try:
        with open(ruta_archivo, "rb") as foto:
            return bot.send_photo(chat_id, foto, caption=caption, **kwargs)
    except ApiTelegramException as exc:
        if _es_error_reply_no_encontrado(exc):
            kwargs_sin_reply = {k: v for k, v in kwargs.items() if k != "reply_to_message_id"}
            with open(ruta_archivo, "rb") as foto:
                return bot.send_photo(chat_id, foto, caption=caption, **kwargs_sin_reply)
        raise


def construir_teclado_formatos() -> types.InlineKeyboardMarkup:
    markup = types.InlineKeyboardMarkup(row_width=3)
    markup.add(
        types.InlineKeyboardButton("📦 Los 3 formatos (Pack completo)", callback_data="fmt:ALL"),
    )
    markup.add(
        types.InlineKeyboardButton("1:1 Feed", callback_data="fmt:1:1"),
        types.InlineKeyboardButton("16:9 Banner", callback_data="fmt:16:9"),
        types.InlineKeyboardButton("9:16 Story", callback_data="fmt:9:16"),
    )
    return markup


def construir_teclado_motores() -> types.InlineKeyboardMarkup:
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("⚡ Cloudflare FLUX", callback_data="mod:cloudflare"),
        types.InlineKeyboardButton("✨ Gemini Nano Banana", callback_data="mod:gemini"),
        types.InlineKeyboardButton("🎨 OpenAI DALL-E 3", callback_data="mod:dalle"),
        types.InlineKeyboardButton("🔄 Automático", callback_data="mod:auto"),
    )
    return markup


def construir_teclado_confirmacion() -> types.InlineKeyboardMarkup:
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("✅ Sí, generar", callback_data="conf:si"),
        types.InlineKeyboardButton("❌ Cancelar", callback_data="conf:no"),
    )
    return markup


def main():
    if not TELEGRAM_IMAGES_TOKEN:
        raise ValueError("Falta TELEGRAM_IMAGES_TOKEN en el archivo .env")

    bot = telebot.TeleBot(TELEGRAM_IMAGES_TOKEN)
    generador = PromoImageGenerator(
        hf_token=HF_TOKEN,
        gemini_api_key=GEMINI_API_KEY,
        openai_api_key=OPENAI_API_KEY,
        cf_account_id=CLOUDFLARE_ACCOUNT_ID,
        cf_api_token=CLOUDFLARE_API_TOKEN,
    )

    sesiones: dict[int, dict] = {}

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

    @bot.message_handler(commands=["start", "help"])
    def enviar_bienvenida(message):
        _responder_seguro(
            bot,
            message,
            "🎨 *Estudio Creativo Parley.la*\n\n"
            "Escríbeme la idea o el partido que quieres promocionar y te guiaré para elegir "
            "el formato, el motor de IA y confirmar antes de generar.",
            parse_mode="Markdown",
        )

    @bot.message_handler(func=lambda m: bool(m.text) and not m.text.startswith("/"))
    def iniciar_asistente_creativo(message):
        chat_id = message.chat.id
        solicitud = message.text.strip()

        aviso = _responder_seguro(bot, message, "🧠 Interpretando propuesta creativa con Gemini...")
        campana = generador._preparar_campana_gemini(solicitud)

        sesiones[chat_id] = {
            "solicitud": solicitud,
            "campana": campana,
            "formatos": None,
            "motor": None,
        }

        bot.edit_message_text(
            chat_id=chat_id,
            message_id=aviso.message_id,
            text=(
                f"🎯 *Propuesta detectada:* `{campana['titular']}`\n"
                f"📝 _{campana['subtitulo']}_\n\n"
                "📐 *Paso 1 de 3 — Elige el formato de salida:*\n"
                "¿Lo quieres en los 3 formatos o en uno específico?"
            ),
            parse_mode="Markdown",
            reply_markup=construir_teclado_formatos(),
        )

    @bot.callback_query_handler(func=lambda call: True)
    def manejar_botones(call):
        chat_id = call.message.chat.id
        msg_id = call.message.message_id
        datos = call.data or ""
        bot.answer_callback_query(call.id)

        sesion = sesiones.get(chat_id)
        if not sesion:
            bot.edit_message_text(
                chat_id=chat_id,
                message_id=msg_id,
                text="⚠️ Esta sesión expiró. Escribe nuevamente tu solicitud de imagen.",
            )
            return

        if datos.startswith("fmt:"):
            valor_fmt = datos.split(":", 1)[1]
            if valor_fmt == "ALL":
                sesion["formatos"] = ["1:1", "16:9", "9:16"]
                texto_fmt = "Los 3 formatos (1:1, 16:9 y 9:16)"
            else:
                sesion["formatos"] = [valor_fmt]
                texto_fmt = f"Solo formato {valor_fmt}"

            sesion["texto_fmt"] = texto_fmt

            bot.edit_message_text(
                chat_id=chat_id,
                message_id=msg_id,
                text=(
                    f"✅ *Formato:* {texto_fmt}\n\n"
                    "🤖 *Paso 2 de 3 — Elige el motor visual de IA:*\n"
                    "_(Si el modelo seleccionado no tiene cuota disponible, aplicará respaldo automático)_"
                ),
                parse_mode="Markdown",
                reply_markup=construir_teclado_motores(),
            )

        elif datos.startswith("mod:"):
            motor = datos.split(":", 1)[1]
            sesion["motor"] = motor
            campana = sesion["campana"]

            resumen = (
                "📋 *Paso 3 de 3 — Confirma tu solicitud:*\n\n"
                f"• *Idea original:* {sesion['solicitud']}\n"
                f"• *Titular:* {campana['titular']} ({campana['etiqueta']})\n"
                f"• *Subtítulo:* {campana['subtitulo']}\n"
                f"• *Formato:* {sesion['texto_fmt']}\n"
                f"• *Motor IA:* {ETIQUETAS_MOTORES.get(motor, motor)}\n\n"
                "¿Deseas generar la imagen con esta configuración?"
            )
            bot.edit_message_text(
                chat_id=chat_id,
                message_id=msg_id,
                text=resumen,
                parse_mode="Markdown",
                reply_markup=construir_teclado_confirmacion(),
            )

        elif datos == "conf:no":
            sesiones.pop(chat_id, None)
            bot.edit_message_text(
                chat_id=chat_id,
                message_id=msg_id,
                text="❌ Solicitud cancelada. Escribe una nueva idea cuando quieras.",
            )

        elif datos == "conf:si":
            bot.edit_message_text(
                chat_id=chat_id,
                message_id=msg_id,
                text="🎨 Generando tu diseño con Safe Zones... dame unos segundos.",
            )

            try:
                with _indicador_accion(chat_id, "typing"):
                    resultados = generador.generar_campana(
                        concepto=sesion["solicitud"],
                        formatos=sesion["formatos"],
                        prefijo=f"tg_{chat_id}",
                        motor=sesion["motor"],
                        campana_precalculada=sesion["campana"],
                    )

                motor_real = resultados[0]["motor_usado"] if resultados else "Desconocido"
                for item in resultados:
                    try:
                        bot.send_chat_action(chat_id, "upload_photo")
                    except Exception:
                        pass
                    caption = (
                        f"{item['titular']} • {item['etiqueta']} ({item['formato']}) • Parley.la\n"
                        f"Motor: {item['motor_usado']}"
                    )
                    _enviar_foto_segura(bot, chat_id, item["archivo"], caption=caption)

                bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=msg_id,
                    text=f"✅ ¡Listo! Diseño generado con *{motor_real}*.",
                    parse_mode="Markdown",
                )
            except Exception as exc:
                print(f"[Error Bot Imágenes]: {type(exc).__name__}: {_sanitizar_error(exc)}")
                bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=msg_id,
                    text="❌ Ocurrió un inconveniente temporal al generar la imagen. Por favor intenta nuevamente en unos segundos.",
                )
            finally:
                sesiones.pop(chat_id, None)

    print("=== BOT CREATIVO INTERACTIVO INICIADO (Presiona Ctrl + C para detener) ===")
    bot.infinity_polling(timeout=60, long_polling_timeout=60, skip_pending=True)


if __name__ == "__main__":
    main()
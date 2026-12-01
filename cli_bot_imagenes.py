import telebot
from telebot import types
from config.settings import (
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    GEMINI_API_KEY,
    HF_TOKEN,
    OPENAI_API_KEY,
    TELEGRAM_IMAGES_TOKEN,
)
from core.image_generator import PromoImageGenerator

ETIQUETAS_MOTORES = {
    "cloudflare": "Cloudflare FLUX.1-schnell (Activo)",
    "gemini": "Gemini Nano Banana",
    "dalle": "OpenAI DALL-E 3",
    "auto": "Automático (Failover inteligente)",
}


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

    @bot.message_handler(commands=["start", "help"])
    def enviar_bienvenida(message):
        bot.reply_to(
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

        aviso = bot.reply_to(message, "🧠 Interpretando propuesta creativa con Gemini...")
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
                resultados = generador.generar_campana(
                    concepto=sesion["solicitud"],
                    formatos=sesion["formatos"],
                    prefijo=f"tg_{chat_id}",
                    motor=sesion["motor"],
                    campana_precalculada=sesion["campana"],
                )

                motor_real = resultados[0]["motor_usado"] if resultados else "Desconocido"
                for item in resultados:
                    caption = (
                        f"{item['titular']} • {item['etiqueta']} ({item['formato']}) • Parley.la\n"
                        f"Motor: {item['motor_usado']}"
                    )
                    with open(item["archivo"], "rb") as foto:
                        bot.send_photo(chat_id, foto, caption=caption)

                bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=msg_id,
                    text=f"✅ ¡Listo! Diseño generado con *{motor_real}*.",
                    parse_mode="Markdown",
                )
            except Exception as exc:
                bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=msg_id,
                    text=f"❌ Ocurrió un error al generar la imagen: {exc}",
                )
            finally:
                sesiones.pop(chat_id, None)

    print("=== BOT CREATIVO INTERACTIVO INICIADO (Presiona Ctrl + C para detener) ===")
    bot.infinity_polling(timeout=60, long_polling_timeout=60)


if __name__ == "__main__":
    main()
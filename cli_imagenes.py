import sys
import telebot
from config.settings import GEMINI_API_KEY, HF_TOKEN, OPENAI_API_KEY, TELEGRAM_IMAGES_TOKEN
from core.image_generator import PromoImageGenerator


def main():
    if not TELEGRAM_IMAGES_TOKEN:
        print("[ERROR]: Falta TELEGRAM_IMAGES_TOKEN en tu archivo .env.", file=sys.stderr)
        sys.exit(1)

    bot = telebot.TeleBot(TELEGRAM_IMAGES_TOKEN, parse_mode=None)
    generador = PromoImageGenerator(
        hf_token=HF_TOKEN,
        gemini_api_key=GEMINI_API_KEY,
        openai_api_key=OPENAI_API_KEY,
    )

    @bot.message_handler(commands=["start", "ayuda"])
    def bienvenida(message):
        texto = (
            "¡Hola! Soy el asistente creativo de Parley.la.\n\n"
            "Escríbeme cualquier partido, jornada o promoción en lenguaje natural. "
            "Interpretaré el deporte y generaré las 3 piezas oficiales (1:1 Feed, 16:9 Banner y 9:16 Story) "
            "con zonas seguras y branding de la marca.\n\n"
            "Ejemplo:\n"
            "«Crea una imagen del Caracas vs Tiburones, béisbol de hoy 29/11»"
        )
        bot.reply_to(message, texto)

    @bot.message_handler(func=lambda m: bool(m.text))
    def procesar_solicitud(message):
        chat_id = message.chat.id
        peticion = message.text.strip()

        aviso = bot.reply_to(
            message,
            "Analizando tu solicitud con el Director Creativo IA y generando las 3 piezas oficiales (1:1, 16:9 y 9:16)...",
        )
        bot.send_chat_action(chat_id, "upload_photo")

        try:
            resultados = generador.generar_campana(concepto=peticion, prefijo=f"tg_{chat_id}")

            for item in resultados:
                caption = f"{item['titular']} • {item['etiqueta']} ({item['formato']}) • Parley.la"
                with open(item["archivo"], "rb") as foto:
                    bot.send_photo(chat_id, foto, caption=caption)

            bot.delete_message(chat_id, aviso.message_id)
        except Exception as exc:
            print(f"[Error Telegram Imágenes]: {exc}", file=sys.stderr)
            bot.edit_message_text(
                f"Ocurrió un inconveniente al generar la campaña: {exc}",
                chat_id=chat_id,
                message_id=aviso.message_id,
            )

    print("=== BOT CREATIVO DE IMÁGENES INICIADO (Presiona Ctrl + C para detener) ===")
    bot.infinity_polling(timeout=20, long_polling_timeout=15)


if __name__ == "__main__":
    main()
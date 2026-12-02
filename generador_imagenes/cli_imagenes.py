import argparse
import sys
from config.settings import (
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    GEMINI_API_KEY,
    HF_TOKEN,
    OPENAI_API_KEY,
)
from core.image_generator import PromoImageGenerator, _sanitizar_error

OPCIONES_FORMATO = {
    "": ["1:1"],
    "1": ["1:1"],
    "1:1": ["1:1"],
    "2": ["16:9"],
    "16:9": ["16:9"],
    "3": ["9:16"],
    "9:16": ["9:16"],
    "4": ["1:1", "16:9", "9:16"],
    "todos": ["1:1", "16:9", "9:16"],
}


def _resolver_formatos(entrada: str) -> list[str] | None:
    return OPCIONES_FORMATO.get(entrada.strip().lower())


def _ejecutar_generacion(
    generador: PromoImageGenerator,
    prompt: str,
    formatos: list[str],
    titular_personalizado: str | None = None,
    motor: str = "auto",
) -> None:
    print("\nGenerando pieza(s) promocional(es)...")
    try:
        resultados = generador.generar_campana(
            concepto=prompt,
            formatos=formatos,
            motor=motor,
            titular_personalizado=titular_personalizado,
        )
        print("\n=== RESULTADO ===")
        for item in resultados:
            print(
                f"• Formato {item['formato']} ({item['dimensiones']}) | "
                f"Motor: {item['motor_usado']} | "
                f"Archivo: {item['archivo']}"
            )
        print()
    except Exception as exc:
        print(
            f"[ERROR]: {type(exc).__name__}: {_sanitizar_error(exc)}\n",
            file=sys.stderr,
        )


def _modo_interactivo(generador: PromoImageGenerator) -> None:
    print("=" * 64)
    print("  ESTUDIO CREATIVO PARLEY.LA — MODO TERMINAL INTERACTIVO")
    print("  Escribe 'salir' o 'exit' en cualquier momento para terminar.")
    print("=" * 64)

    while True:
        try:
            prompt = input("\nPrompt o descripción de la pieza: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSaliendo del Estudio Creativo Parley.la.")
            break

        if prompt.lower() in ("salir", "exit"):
            print("Saliendo del Estudio Creativo Parley.la.")
            break

        if not prompt:
            print("Por favor ingresa una descripción o escribe 'salir' para terminar.")
            continue

        print(
            "\nElige el formato de salida:\n"
            "  1 -> 1:1   (Post cuadrado, por defecto)\n"
            "  2 -> 16:9  (Banner horizontal)\n"
            "  3 -> 9:16  (Story vertical)\n"
            "  4 -> todos (Genera los 3 formatos)"
        )

        formatos: list[str] | None = None
        salir = False
        while formatos is None:
            try:
                seleccion = input("Formato [1]: ").strip()
            except (EOFError, KeyboardInterrupt):
                salir = True
                break

            if seleccion.lower() in ("salir", "exit"):
                salir = True
                break

            formatos = _resolver_formatos(seleccion)
            if formatos is None:
                print("Opción no válida. Elige 1, 2, 3, 4 o presiona Enter para 1:1.")

        if salir:
            print("\nSaliendo del Estudio Creativo Parley.la.")
            break

        try:
            titular = input("Texto/titular personalizado (Enter para automático): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSaliendo del Estudio Creativo Parley.la.")
            break

        if titular.lower() in ("salir", "exit"):
            print("Saliendo del Estudio Creativo Parley.la.")
            break

        _ejecutar_generacion(
            generador=generador,
            prompt=prompt,
            formatos=formatos,
            titular_personalizado=titular or None,
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generador CLI de piezas promocionales Parley.la (sin Telegram)."
    )
    parser.add_argument(
        "--prompt",
        type=str,
        default="",
        help="Prompt o descripción de la pieza para ejecución directa de un solo disparo.",
    )
    parser.add_argument(
        "--formato",
        type=str,
        default="1",
        choices=["1", "2", "3", "4", "1:1", "16:9", "9:16", "todos"],
        help="Formato de salida: 1/1:1 (defecto), 2/16:9, 3/9:16, 4/todos.",
    )
    parser.add_argument(
        "--titular",
        type=str,
        default="",
        help="Titular personalizado opcional (si se omite, lo genera el LLM).",
    )
    parser.add_argument(
        "--motor",
        type=str,
        default="auto",
        choices=["auto", "cloudflare", "dalle", "gemini", "gratis"],
        help="Motor visual de IA (por defecto: auto).",
    )
    args = parser.parse_args()

    generador = PromoImageGenerator(
        hf_token=HF_TOKEN,
        gemini_api_key=GEMINI_API_KEY,
        openai_api_key=OPENAI_API_KEY,
        cf_account_id=CLOUDFLARE_ACCOUNT_ID,
        cf_api_token=CLOUDFLARE_API_TOKEN,
    )

    if args.prompt.strip():
        formatos = _resolver_formatos(args.formato) or ["1:1"]
        _ejecutar_generacion(
            generador=generador,
            prompt=args.prompt.strip(),
            formatos=formatos,
            titular_personalizado=args.titular.strip() or None,
            motor=args.motor,
        )
        return

    _modo_interactivo(generador)


if __name__ == "__main__":
    main()

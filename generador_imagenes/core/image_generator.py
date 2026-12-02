import base64
from datetime import datetime
import json
import random
import re
import time
import urllib.parse
from io import BytesIO
from pathlib import Path
import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
from config.settings import (
    ASPECT_RATIOS,
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    LOGO_FILE,
    OUTPUT_DIR,
)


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


class PromoImageGenerator:
    """
    Motor creativo con IA (Gemini Director de Arte + Cloudflare FLUX.1-schnell / DALL-E 3 / Nano Banana)
    y composición editorial de marca Parley.la con Safe Zones UI.
    """

    TEXT_MODELS = ["gemini-3.6-flash", "gemini-2.5-flash", "gemini-flash-latest"]
    NANO_BANANA_MODELS = ["gemini-2.5-flash-image", "gemini-2.0-flash-exp-image-generation"]
    CF_IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"

    SALIDA_FINAL = {
        "1:1": (1080, 1080),
        "16:9": (1280, 720),
        "9:16": (1080, 1920),
    }

    SAFE_ZONES = {
        "1:1": {"top": 72, "bottom": 84, "left": 72, "right": 72},
        "16:9": {"top": 48, "bottom": 64, "left": 84, "right": 84},
        "9:16": {"top": 250, "bottom": 340, "left": 72, "right": 130},
    }

    AZUL_MARINO = (6, 20, 56, 255)
    ROJO_PARLEY = (218, 30, 40, 255)
    AMARILLO_PARLEY = (255, 222, 0, 255)
    VERDE_ACCION = (56, 176, 48, 255)
    BLANCO = (252, 253, 255, 255)
    TEXTO_OSCURO = (10, 16, 32, 255)

    def __init__(
        self,
        hf_token: str = "",
        gemini_api_key: str = "",
        openai_api_key: str = "",
        cf_account_id: str = CLOUDFLARE_ACCOUNT_ID,
        cf_api_token: str = CLOUDFLARE_API_TOKEN,
        output_dir: Path = OUTPUT_DIR,
    ):
        self.hf_token = hf_token
        self.gemini_api_key = gemini_api_key
        self.openai_api_key = openai_api_key
        self.cf_account_id = cf_account_id
        self.cf_api_token = cf_api_token
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _sanitizar_prompt_visual(self, prompt: str) -> str:
        """Limpia comillas y mantiene el prompt en inglés conciso y descriptivo."""
        limpio = re.sub(r"['\"`]", "", prompt)
        limpio = re.sub(r"\s+", " ", limpio).strip()
        if len(limpio) > 260:
            limpio = limpio[:260].rsplit(" ", 1)[0].rstrip(",")
        return f"{limpio}, no people, no faces, no text, no watermark"

    def _construir_respaldo_inteligente(self, solicitud: str) -> dict:
        """Respaldo semántico local que detecta deporte, equipos y fecha si la cuota de Gemini se agota."""
        limpio = re.sub(
            r"^(por favor\s+)?(crea|genera|haz|dise[ñn]a|armame|prepara)\s+"
            r"(unas?\s+)?(im[aá]genes?|flyers?|banners?|artes?|posts?)\s+"
            r"(referentes?\s+a(l)?|sobre|de(l)?|para|que\s+tenga)\s+",
            "",
            solicitud.strip(),
            flags=re.IGNORECASE,
        )
        limpio = re.sub(
            r"^((el|la|los|las|al|del|de)\s+)*(juego|partido|encuentro|duelo|cl[aá]sico|jornada)?\s*((de(l)?|al|el|la)\s+)*",
            "",
            limpio.strip(),
            flags=re.IGNORECASE,
        ).strip()

        texto_low = solicitud.lower()

        if any(k in texto_low for k in ("beisbol", "béisbol", "lvbp", "mlb", "caracas", "magallanes", "tiburones", "cardenales", "pitcher", "monticulo", "montículo")):
            escena_ia = (
                "Dramatic 3D sports illustration from pitchers mound perspective focusing on a glowing baseball "
                "with fiery red seams flying toward home plate, illuminated night stadium background, electric blue and gold sparks"
            )
            sub_default = "Choque de pelota criolla • Apuesta al ganador y carreras en vivo."
        elif any(k in texto_low for k in ("nba", "basket", "básquet", "baloncesto", "lakers", "celtics")):
            escena_ia = (
                "Dynamic 3D glowing basketball with golden fire trails hovering above sleek dark arena court, "
                "royal blue and crimson volumetric spotlights, dramatic sports broadcast render"
            )
            sub_default = "Tabloncillo encendido • Cuotas en vivo, hándicap y puntos totales."
        elif any(k in texto_low for k in ("futbol", "fútbol", "champions", "premier", "liga", "madrid", "barcelona", "vinotinto")):
            escena_ia = (
                "Futuristic 3D glowing soccer ball bursting with electric blue and gold energy waves on night stadium pitch, "
                "dramatic floodlights, ultra detailed sports broadcast render"
            )
            sub_default = "Acción en la cancha • Combina resultados, goles y tiros de esquina."
        else:
            escena_ia = (
                "Epic 3D sports trophy and glowing energy spheres surrounded by royal blue, crimson red and gold "
                "stadium light beams at night, sleek modern sports broadcast render"
            )
            sub_default = "Multiplica tu jugada hoy mismo con las mejores cuotas en vivo."

        etiqueta = "EVENTO DESTACADO"
        match_fecha = re.search(
            r"\b(hoy|ma[ñn]ana|lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)(\s+\d{1,2}/\d{1,2})?\b",
            solicitud,
            flags=re.IGNORECASE,
        )
        if match_fecha:
            etiqueta = f"JORNADA • {match_fecha.group(0).upper()}"

        match_vs = re.search(
            r"([a-zA-ZáéíóúÁÉÍÓÚñÑ0-9]+(?:\s+[a-zA-ZáéíóúÁÉÍÓÚñÑ0-9]+)?)\s+vs\.?\s+([a-zA-ZáéíóúÁÉÍÓÚñÑ0-9]+)",
            limpio,
            flags=re.IGNORECASE,
        )
        if match_vs:
            eq1 = re.sub(r"^(del|de|al|el|la)\s+", "", match_vs.group(1).strip(), flags=re.IGNORECASE).upper()
            eq2 = match_vs.group(2).strip().upper()
            titular = f"{eq1} VS {eq2}"
        else:
            titular = limpio.split(",")[0].strip().upper()[:34]

        return {
            "prompt_visual": self._sanitizar_prompt_visual(escena_ia),
            "etiqueta": etiqueta,
            "titular": titular,
            "subtitulo": sub_default,
        }

    def _obtener_modelos_texto_disponibles(self) -> list[str]:
        modelos = list(self.TEXT_MODELS)
        if not self.gemini_api_key:
            return modelos
        try:
            res = requests.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                headers={"x-goog-api-key": self.gemini_api_key},
                timeout=10,
            )
            if res.ok:
                for item in res.json().get("models", []):
                    nombre = item.get("name", "").replace("models/", "")
                    metodos = item.get("supportedGenerationMethods", [])
                    if "generateContent" in metodos and "flash" in nombre and "image" not in nombre:
                        if nombre not in modelos:
                            modelos.append(nombre)
        except Exception:
            pass
        return modelos

    def _preparar_campana_gemini(self, solicitud: str) -> dict:
        """Usa Gemini como Director Creativo para interpretar la solicitud y redactar copy real."""
        por_defecto = self._construir_respaldo_inteligente(solicitud)

        if not self.gemini_api_key:
            return por_defecto

        instruccion = (
            "Eres Director Creativo de Parley.la (casa de apuestas deportivas en Venezuela). "
            "Interpreta la solicitud del usuario y devuelve ÚNICAMENTE un JSON válido con estas 4 claves:\n"
            "1. 'etiqueta': cintillo corto en MAYÚSCULAS con liga/deporte y fecha si existe (máx. 3 palabras, ej: 'LVBP • 02/12').\n"
            "2. 'titular': título comercial limpio en MAYÚSCULAS en español (máx. 4 palabras, sin verbos como 'crea' ni artículos iniciales, "
            "ej: 'CARACAS VS MAGALLANES').\n"
            "3. 'subtitulo': frase publicitaria persuasiva en español adaptada al evento (entre 6 y 10 palabras).\n"
            "4. 'prompt_visual': prompt detallado en inglés (máx. 35 palabras, SIN apóstrofes ni comillas) describiendo una ilustración "
            "deportiva 3D épica fiel a lo pedido (ej: vista desde el montículo del pitcher con pelota iluminada y estadio nocturno, "
            "luces azul eléctrico, rojo y dorado). PROHIBIDO incluir personas, jugadores, rostros o texto.\n\n"
            f"Solicitud: {solicitud}"
        )

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.gemini_api_key,
        }

        for modelo in self._obtener_modelos_texto_disponibles():
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
            payload = {"contents": [{"parts": [{"text": instruccion}]}]}
            try:
                res = requests.post(url, headers=headers, json=payload, timeout=15)
                if res.ok:
                    candidates = res.json().get("candidates") or []
                    if not candidates:
                        continue
                    parts = (candidates[0].get("content") or {}).get("parts") or []
                    if not parts or "text" not in parts[0]:
                        continue
                    raw = str(parts[0]["text"]).strip()
                    match_json = re.search(r"\{.*\}", raw, re.DOTALL)
                    if match_json:
                        data = json.loads(match_json.group(0))
                        print(f"   [Director IA Gemini ({modelo})] Campaña interpretada con éxito.")
                        return {
                            "prompt_visual": self._sanitizar_prompt_visual(data["prompt_visual"]),
                            "etiqueta": str(data.get("etiqueta", por_defecto["etiqueta"])).upper().strip(),
                            "titular": str(data["titular"]).upper().strip(),
                            "subtitulo": str(data["subtitulo"]).strip(),
                        }
            except Exception:
                continue

        print("   [Director IA] Usando respaldo semántico local.")
        return por_defecto

    def _generar_con_cloudflare_ai(self, prompt: str) -> Image.Image | None:
        """Genera ilustración en alta definición usando FLUX.1-schnell en Cloudflare Workers AI."""
        if not self.cf_account_id or not self.cf_api_token:
            return None

        url = f"https://api.cloudflare.com/client/v4/accounts/{self.cf_account_id}/ai/run/{self.CF_IMAGE_MODEL}"
        headers = {
            "Authorization": f"Bearer {self.cf_api_token}",
            "Content-Type": "application/json",
        }
        payload = {"prompt": prompt}

        try:
            res = requests.post(url, headers=headers, json=payload, timeout=60)
            if res.status_code == 200:
                content_type = res.headers.get("content-type", "")
                if content_type.startswith("image/"):
                    print(f"   [Motor Visual] Ilustración generada con Cloudflare Workers AI ({self.CF_IMAGE_MODEL})")
                    return Image.open(BytesIO(res.content)).convert("RGB")

                data = res.json()
                b64_img = data.get("result", {}).get("image")
                if b64_img:
                    print(f"   [Motor Visual] Ilustración generada con Cloudflare Workers AI ({self.CF_IMAGE_MODEL})")
                    return Image.open(BytesIO(base64.b64decode(b64_img))).convert("RGB")
            else:
                print(f"   [Motor Visual] Cloudflare Workers AI devolvió HTTP {res.status_code}")
        except Exception as exc:
            print(f"   [Motor Visual] Error conectando con Cloudflare Workers AI: {type(exc).__name__}: {_sanitizar_error(exc)}")

        return None

    def _generar_con_dalle3(self, prompt: str) -> Image.Image | None:
        if not self.openai_api_key:
            return None

        headers = {
            "Authorization": f"Bearer {self.openai_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": "dall-e-3",
            "prompt": prompt,
            "n": 1,
            "size": "1024x1024",
            "response_format": "b64_json",
        }
        try:
            res = requests.post("https://api.openai.com/v1/images/generations", headers=headers, json=payload, timeout=60)
            if res.status_code == 200:
                print("   [Motor Visual] Ilustración generada con OpenAI DALL-E 3")
                b64 = res.json()["data"][0]["b64_json"]
                return Image.open(BytesIO(base64.b64decode(b64))).convert("RGB")
        except Exception:
            pass
        return None

    def _generar_con_nano_banana(self, prompt: str) -> Image.Image | None:
        if not self.gemini_api_key:
            return None

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.gemini_api_key,
        }

        for modelo in self.NANO_BANANA_MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseModalities": ["IMAGE"]},
            }
            try:
                res = requests.post(url, headers=headers, json=payload, timeout=45)
                if res.status_code == 200:
                    candidates = res.json().get("candidates") or []
                    if not candidates:
                        continue
                    parts = (candidates[0].get("content") or {}).get("parts") or []
                    for part in parts:
                        inline = part.get("inlineData") or part.get("inline_data")
                        if inline and "data" in inline:
                            print(f"   [Motor Visual] Ilustración generada con Gemini Nano Banana ({modelo})")
                            return Image.open(BytesIO(base64.b64decode(inline["data"]))).convert("RGB")
            except Exception:
                pass

        return None

    def _generar_con_diffusion_gratuito(self, prompt: str) -> Image.Image | None:
        prompt_codificado = urllib.parse.quote(prompt)
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "image/avif,image/webp,image/png,image/*,*/*",
        }

        for intento in range(1, 4):
            seed = random.randint(1, 999999)
            url = f"https://image.pollinations.ai/prompt/{prompt_codificado}?width=768&height=768&nologo=true&seed={seed}"
            try:
                res = requests.get(url, headers=headers, timeout=60)
                if res.status_code == 200 and res.headers.get("content-type", "").startswith("image/"):
                    img = Image.open(BytesIO(res.content)).convert("RGB")
                    w, h = img.size
                    print("   [Motor Visual] Ilustración generada con respaldo abierto (768x768)")
                    return img.crop((0, 0, w, int(h * 0.90)))
            except Exception:
                pass
            time.sleep(3 * intento)

        return None

    def _obtener_arte_base(self, prompt: str, motor: str = "auto") -> Image.Image:
        mapa_motores = {
            "cloudflare": ("Cloudflare FLUX.1-schnell", self._generar_con_cloudflare_ai),
            "dalle": ("OpenAI DALL-E 3", self._generar_con_dalle3),
            "gemini": ("Gemini Nano Banana", self._generar_con_nano_banana),
            "gratis": ("Difusión Abierta", self._generar_con_diffusion_gratuito),
        }

        orden_claves = ["cloudflare", "dalle", "gemini", "gratis"]
        if motor in mapa_motores:
            orden_claves.remove(motor)
            orden_claves.insert(0, motor)

        for clave in orden_claves:
            nombre_motor, generador = mapa_motores[clave]
            img = generador(prompt)
            if img is not None:
                self.ultimo_motor_usado = nombre_motor
                img = ImageEnhance.Contrast(img).enhance(1.10)
                img = ImageEnhance.Color(img).enhance(1.14)
                return img

        self.ultimo_motor_usado = "Fondo Degradado Parley (Respaldo Local)"
        print("   [Aviso] Ningún servicio externo devolvió imagen; usando fondo degradado Parley.")
        fondo = Image.new("RGB", (1024, 1024), (6, 20, 56))
        draw = ImageDraw.Draw(fondo)
        for y in range(1024):
            r = int(6 + (18 * (1 - y / 1024)))
            g = int(20 + (55 * (1 - y / 1024)))
            b = int(56 + (135 * (1 - y / 1024)))
            draw.line([(0, y), (1024, y)], fill=(r, g, b))
        return fondo

    def _cargar_fuente(self, size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        candidatas = ["segoeuib.ttf", "arialbd.ttf"] if bold else ["segoeui.ttf", "arial.ttf"]
        for nombre in candidatas:
            try:
                return ImageFont.truetype(nombre, size)
            except OSError:
                continue
        return ImageFont.load_default(size=size)

    def _ajustar_texto_pixeles(
        self, draw: ImageDraw.ImageDraw, texto: str, max_ancho: int, tam_inicial: int, bold: bool = True, max_lineas: int = 2
    ) -> tuple[list[str], ImageFont.FreeTypeFont | ImageFont.ImageFont]:
        tam = tam_inicial
        palabras = texto.split()

        while tam >= 22:
            fuente = self._cargar_fuente(tam, bold=bold)
            palabra_ancha = max(
                (draw.textbbox((0, 0), p, font=fuente)[2] - draw.textbbox((0, 0), p, font=fuente)[0] for p in palabras),
                default=0,
            )
            if palabra_ancha > max_ancho:
                tam -= 4
                continue

            lineas = []
            actual = ""
            for palabra in palabras:
                candidata = f"{actual} {palabra}".strip()
                ancho = draw.textbbox((0, 0), candidata, font=fuente)[2] - draw.textbbox((0, 0), candidata, font=fuente)[0]
                if ancho <= max_ancho:
                    actual = candidata
                else:
                    if actual:
                        lineas.append(actual)
                    actual = palabra
            if actual:
                lineas.append(actual)

            if len(lineas) <= max_lineas:
                return lineas, fuente
            tam -= 4

        return [texto], self._cargar_fuente(22, bold=bold)

    def _estampar_logo_parley(self, img: Image.Image, pos_x: int, pos_y: int, target_w: int, fmt: str) -> None:
        escala_logo = 0.28 if fmt == "9:16" else (0.16 if fmt == "16:9" else 0.20)
        if LOGO_FILE.exists():
            try:
                logo = Image.open(LOGO_FILE).convert("RGBA")
                ancho_deseado = max(180, int(target_w * escala_logo))
                ratio = ancho_deseado / logo.width
                nuevo_tam = (ancho_deseado, int(logo.height * ratio))
                logo = logo.resize(nuevo_tam, Image.Resampling.LANCZOS)
                img.paste(logo, (pos_x, pos_y), logo)
                return
            except Exception:
                pass

        draw = ImageDraw.Draw(img)
        f_logo = self._cargar_fuente(max(32, int(target_w * (0.038 if fmt == "9:16" else 0.030))), bold=True)
        f_sub_logo = self._cargar_fuente(max(13, int(target_w * 0.012)), bold=True)

        txt_main = "PaRLeY.la"
        bbox = draw.textbbox((0, 0), txt_main, font=f_logo)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        box_w = tw + 42
        box_h = th + 34

        draw.rounded_rectangle(
            [pos_x, pos_y, pos_x + box_w, pos_y + box_h],
            radius=14,
            fill=self.AZUL_MARINO,
            outline=self.AMARILLO_PARLEY,
            width=3,
        )
        draw.text(
            (pos_x + box_w // 2, pos_y + (box_h // 2) - 5),
            txt_main,
            font=f_logo,
            fill=self.ROJO_PARLEY,
            stroke_width=2,
            stroke_fill=self.AMARILLO_PARLEY,
            anchor="mm",
        )
        draw.text(
            (pos_x + box_w // 2, pos_y + box_h - 10),
            "EL PARLEY DE VENEZUELA",
            font=f_sub_logo,
            fill=self.BLANCO,
            anchor="mm",
        )

    def _componer_pieza_final(self, arte_base: Image.Image, fmt: str, campana: dict) -> Image.Image:
        target_w, target_h = self.SALIDA_FINAL[fmt]
        zona = self.SAFE_ZONES[fmt]

        safe_left = zona["left"]
        safe_top = zona["top"]
        safe_right = target_w - zona["right"]
        safe_bottom = target_h - zona["bottom"]
        ancho_util = safe_right - safe_left

        src_w, src_h = arte_base.size
        escala = max(target_w / src_w, target_h / src_h)
        nw, nh = int(src_w * escala), int(src_h * escala)
        img = arte_base.resize((nw, nh), Image.Resampling.LANCZOS)
        left = (nw - target_w) // 2
        top = (nh - target_h) // 2
        img = img.crop((left, top, left + target_w, top + target_h)).convert("RGBA")

        overlay = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
        draw_ov = ImageDraw.Draw(overlay)

        fin_top = safe_top + int(target_h * 0.11)
        for y in range(0, fin_top):
            progreso = 1.0 - (y / fin_top)
            alpha = int(150 * (progreso ** 1.35))
            draw_ov.line([(0, y), (target_w, y)], fill=(5, 16, 46, alpha))

        if fmt == "9:16":
            centro_texto = safe_bottom - 210
            radio_sombra = 470
            for y in range(max(0, centro_texto - radio_sombra), target_h):
                dist = abs(y - centro_texto)
                factor = max(0.0, 1.0 - (dist / radio_sombra))
                alpha = int(210 * (factor ** 1.15))
                draw_ov.line([(0, y), (target_w, y)], fill=(5, 16, 46, alpha))
        else:
            inicio_grad = max(int(target_h * 0.44), safe_bottom - int(target_h * 0.36))
            for y in range(inicio_grad, target_h):
                progreso = min(1.0, (y - inicio_grad) / max(1, (safe_bottom - inicio_grad)))
                alpha = int(235 * (progreso ** 1.25))
                draw_ov.line([(0, y), (target_w, y)], fill=(5, 16, 46, alpha))

        img = Image.alpha_composite(img, overlay)
        self._estampar_logo_parley(img, safe_left, safe_top, target_w, fmt)

        draw = ImageDraw.Draw(img)

        tam_tit_base = int(target_w * (0.052 if fmt == "16:9" else (0.068 if fmt == "1:1" else 0.082)))
        f_cta = self._cargar_fuente(max(22, int(tam_tit_base * 0.31)), bold=True)
        cta_txt = "JUEGA EN PARLEY.LA  >>"
        bbox_c = draw.textbbox((0, 0), cta_txt, font=f_cta)
        cta_w = min(ancho_util, (bbox_c[2] - bbox_c[0]) + 52)
        cta_h = (bbox_c[3] - bbox_c[1]) + 26

        max_text_w = (ancho_util - cta_w - 40) if fmt == "16:9" else ancho_util

        lineas_titulo, f_titulo = self._ajustar_texto_pixeles(
            draw, campana["titular"], max_text_w, tam_tit_base, bold=True, max_lineas=2
        )
        tam_sub_base = max(24, int(f_titulo.size * 0.44))
        lineas_sub, f_sub = self._ajustar_texto_pixeles(
            draw, campana["subtitulo"], max_text_w, tam_sub_base, bold=False, max_lineas=2
        )
        f_tag = self._cargar_fuente(max(19, int(f_titulo.size * 0.28)), bold=True)

        alto_tag = 44
        alto_tit = len(lineas_titulo) * int(f_titulo.size * 1.15)
        alto_sub = len(lineas_sub) * int(f_sub.size * 1.28)
        alto_cta_bloque = (22 + cta_h) if fmt != "16:9" else 0
        total_h = alto_tag + 16 + alto_tit + 10 + alto_sub + alto_cta_bloque

        y = safe_bottom - total_h

        tag_txt = campana["etiqueta"]
        bbox_t = draw.textbbox((0, 0), tag_txt, font=f_tag)
        tag_w = min(max_text_w, (bbox_t[2] - bbox_t[0]) + 38)
        tag_h = (bbox_t[3] - bbox_t[1]) + 18
        draw.rounded_rectangle([safe_left, y, safe_left + tag_w, y + tag_h], radius=10, fill=self.VERDE_ACCION)
        draw.text((safe_left + tag_w // 2, y + tag_h // 2), tag_txt, font=f_tag, fill=self.BLANCO, anchor="mm")
        y += tag_h + 16

        for idx, linea in enumerate(lineas_titulo):
            color = self.BLANCO if idx == 0 else self.AMARILLO_PARLEY
            draw.text((safe_left, y), linea, font=f_titulo, fill=color)
            y += int(f_titulo.size * 1.15)

        y += 8
        for linea_s in lineas_sub:
            draw.text((safe_left, y), linea_s, font=f_sub, fill=(226, 232, 240, 255))
            y += int(f_sub.size * 1.28)

        if fmt == "16:9":
            cta_x = safe_right - cta_w
            cta_y = safe_bottom - cta_h
        else:
            cta_x = safe_left
            cta_y = y + 18

        draw.rounded_rectangle([cta_x, cta_y, cta_x + cta_w, cta_y + cta_h], radius=cta_h // 2, fill=self.AMARILLO_PARLEY)
        draw.text((cta_x + cta_w // 2, cta_y + cta_h // 2), cta_txt, font=f_cta, fill=self.TEXTO_OSCURO, anchor="mm")

        return img.convert("RGB")

    def generar_campana(
        self,
        concepto: str,
        formatos: list[str] | None = None,
        prefijo: str = "parley_promo",
        motor: str = "auto",
        campana_precalculada: dict | None = None,
        titular_personalizado: str | None = None,
    ) -> list[dict]:
        formatos_activos = formatos or list(ASPECT_RATIOS.keys())
        campana = dict(campana_precalculada or self._preparar_campana_gemini(concepto))
        if titular_personalizado and titular_personalizado.strip():
            campana["titular"] = titular_personalizado.strip().upper()
        print(f"\n[Etiqueta]:  {_enmascarar_pii(campana['etiqueta'])}")
        print(f"[Titular]:   {_enmascarar_pii(campana['titular'])}")
        print(f"[Subtítulo]: {_enmascarar_pii(campana['subtitulo'])}")
        print(f"[Motor sol.]: {motor.upper()}")
        print(f"[Prompt IA]: {_enmascarar_pii(campana['prompt_visual'])}\n")

        arte_maestro = self._obtener_arte_base(campana["prompt_visual"], motor=motor)
        resultados = []

        for fmt in formatos_activos:
            if fmt not in ASPECT_RATIOS:
                raise ValueError(f"Formato inválido: {fmt}. Opciones: {list(ASPECT_RATIOS.keys())}")

            out_w, out_h = self.SALIDA_FINAL[fmt]
            print(f"-> Componiendo {fmt} ({out_w}x{out_h}) con Safe Zones...")

            pieza_final = self._componer_pieza_final(arte_maestro, fmt, campana)

            formato_limpio = fmt.replace(":", "x")
            while True:
                ahora = datetime.now()
                timestamp = ahora.strftime("%Y%m%d_%H%M%S")
                ms = f"{ahora.microsecond // 1000:03d}"
                ruta_salida = self.output_dir / f"parley_{formato_limpio}_{timestamp}_{ms}.png"
                if not ruta_salida.exists():
                    break
                time.sleep(0.002)

            buffer = BytesIO()
            pieza_final.save(buffer, format="PNG", optimize=True)
            ruta_salida.write_bytes(buffer.getvalue())

            resultados.append({
                "formato": fmt,
                "dimensiones": f"{out_w}x{out_h}",
                "archivo": str(ruta_salida),
                "titular": campana["titular"],
                "etiqueta": campana["etiqueta"],
                "motor_usado": getattr(self, "ultimo_motor_usado", motor),
            })
            print(f"   [OK] Guardado: {ruta_salida}")

        return resultados
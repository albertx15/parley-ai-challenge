import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
if (BASE_DIR / ".env").exists():
    load_dotenv(BASE_DIR / ".env")
else:
    load_dotenv(BASE_DIR.parent / ".env")

OUTPUT_DIR = BASE_DIR / "output"
ASSETS_DIR = BASE_DIR / "assets"
LOGO_FILE = ASSETS_DIR / "logo_parley.png"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
TELEGRAM_IMAGES_TOKEN = os.getenv("TELEGRAM_IMAGES_TOKEN", "").strip()
HF_TOKEN = os.getenv("HF_TOKEN", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()

ASPECT_RATIOS = {
    "1:1": {"width": 768, "height": 768, "label": "Cuadrado (Feed Instagram/Facebook)"},
    "16:9": {"width": 896, "height": 512, "label": "Horizontal (Banner Web / X)"},
    "9:16": {"width": 512, "height": 896, "label": "Vertical (Stories / Reels / TikTok)"},
}

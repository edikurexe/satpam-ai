"""
config.py – Konfigurasi satpam-ai
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# DB path: selalu relatif ke direktori bot, bukan cwd
DB_PATH = os.getenv("DB_PATH", "satpam.db")
if not os.path.isabs(DB_PATH):
    DB_PATH = str(Path(__file__).parent / DB_PATH)

DEFAULT_WARN_LIMIT = int(os.getenv("DEFAULT_WARN_LIMIT", "3"))
ENFORCE_USERNAME = os.getenv("ENFORCE_USERNAME", "true").lower() == "true"
LOG_CHANNEL_ID = os.getenv("LOG_CHANNEL_ID", "")

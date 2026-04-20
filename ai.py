"""
ai.py – AI Module (Gemini Flash) untuk moderasi konten.
Layered filtering: regex dulu, baru panggil API kalau perlu.
Menggunakan google-genai (SDK baru).
"""
import re
import json
import logging
from google import genai
from config import GEMINI_API_KEY

logger = logging.getLogger(__name__)

# Konfigurasi Gemini client
if GEMINI_API_KEY:
    client = genai.Client(api_key=GEMINI_API_KEY)
    MODEL = "gemini-2.5-flash"
else:
    client = None
    MODEL = None
    logger.warning("GEMINI_API_KEY tidak diset — AI moderation disabled")

# === LAYER 1: Regex patterns ===

SPAM_PATTERNS = [
    r"https?://t\.me/\+",
    r"https?://t\.me/joinchat",
    r"https?://bit\.ly/",
    r"https?://tinyurl\.com/",
    r"wa\.me/\d+",
    r"\+62\s?\d{3,4}[\s-]?\d{3,4}[\s-]?\d{3,5}",
    r"0\d{2,3}[\s-]?\d{3,4}[\s-]?\d{3,5}",
]

PROMO_KEYWORDS = [
    r"\bjual\b", r"\bmurah\b", r"\bdiskon\b", r"\bpromo\b",
    r"\border\b", r"\bready\s?stock\b", r"\bcod\b",
    r"\bwa\s?:\s?0", r"\bharga\b.*\brp\b", r"\brp\b.*\bribu\b",
    r"\bopen\s?(order|po|pre.?order)\b",
]

SUSPICIOUS_INDICATORS = [
    r"[A-Z\s]{20,}",
    r"[!]{3,}",
    r"(.)\1{4,}",
    r"\b(free|gratis|giveaway|hadiah|menang|winner)\b",
]

SAFE_RESULT = {
    "is_spam": False,
    "is_toxic": False,
    "is_sara": False,
    "is_promo": False,
    "confidence": 0.0,
    "reason": "",
}


def _check_regex(text: str) -> dict | None:
    """Layer 1: Cek regex. Return result jika match, None jika perlu AI."""
    text_lower = text.lower()

    for pattern in SPAM_PATTERNS:
        if re.search(pattern, text_lower, re.IGNORECASE):
            return {
                "is_spam": True, "is_toxic": False, "is_sara": False,
                "is_promo": False, "confidence": 0.9,
                "reason": "Terdeteksi link/nomor mencurigakan",
            }

    promo_matches = sum(
        1 for p in PROMO_KEYWORDS if re.search(p, text_lower, re.IGNORECASE)
    )
    if promo_matches >= 2:
        return {
            "is_spam": False, "is_toxic": False, "is_sara": False,
            "is_promo": True, "confidence": 0.8,
            "reason": f"Terdeteksi {promo_matches} kata kunci promosi",
        }

    return None


def _needs_ai_check(text: str) -> bool:
    """Tentukan apakah pesan perlu dicek AI."""
    if len(text) < 15:
        return False
    for pattern in SUSPICIOUS_INDICATORS:
        if re.search(pattern, text, re.IGNORECASE):
            return True
    if len(text) > 200:
        return True
    return False


async def analyze_message(text: str) -> dict:
    """Analisis pesan: regex -> filter -> Gemini API."""
    if not text or not text.strip():
        return SAFE_RESULT.copy()

    # Layer 1: Regex
    regex_result = _check_regex(text)
    if regex_result:
        return regex_result

    # Layer 2: Perlu AI?
    if not _needs_ai_check(text):
        return SAFE_RESULT.copy()

    # Layer 3: Gemini
    if client is None:
        return SAFE_RESULT.copy()

    try:
        return await _gemini_analyze(text)
    except Exception as e:
        logger.error(f"Gemini API error: {e}")
        return SAFE_RESULT.copy()


async def _gemini_analyze(text: str) -> dict:
    """Panggil Gemini untuk analisis konten."""
    prompt = (
        "Kamu adalah moderator grup Telegram Indonesia. "
        "Analisis pesan berikut dan tentukan apakah melanggar aturan.\n\n"
        f'Pesan: "{text}"\n\n'
        "Jawab HANYA dalam format JSON (tanpa markdown, tanpa penjelasan lain):\n"
        '{"is_spam": true/false, "is_toxic": true/false, "is_sara": true/false, '
        '"is_promo": true/false, "confidence": 0.0-1.0, "reason": "penjelasan singkat"}\n\n'
        "Kriteria:\n"
        "- is_spam: pesan sampah, link mencurigakan, forward massal\n"
        "- is_toxic: kata kasar, hinaan, ancaman, bullying\n"
        "- is_sara: ujaran kebencian SARA\n"
        "- is_promo: promosi/jualan yang tidak diminta\n"
        "- confidence: 0.0 = tidak yakin, 1.0 = sangat yakin\n"
        "- reason: alasan singkat dalam bahasa Indonesia"
    )

    response = await client.aio.models.generate_content(
        model=MODEL,
        contents=prompt,
    )
    raw = response.text.strip()

    # Bersihkan markdown code blocks
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\n?", "", raw)
        raw = re.sub(r"\n?```$", "", raw)

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning(f"Gemini returned invalid JSON: {raw[:200]}")
        return SAFE_RESULT.copy()

    # Validasi keys
    expected = {"is_spam", "is_toxic", "is_sara", "is_promo", "confidence", "reason"}
    if not expected.issubset(result.keys()):
        logger.warning(f"Gemini response missing keys: {result}")
        return SAFE_RESULT.copy()

    return result

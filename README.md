# Satpam-AI 🛡

Bot moderasi grup Telegram dengan AI (Gemini) + regex filtering.

## Fitur

- **3-Layer Filtering**: Regex → Smart Filter → Gemini AI
- **Moderasi**: warn, mute, ban, kick, unban
- **Auto-warn**: user tanpa username
- **AI Detection**: spam, toxic, SARA, promo
- **Per-kategori toggle**: matiin/nyalain filter spesifik
- **Log channel**: kirim log moderasi ke channel terpisah

## Setup

1. Clone repo
2. Buat virtual environment:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
3. Copy `.env.example` ke `.env` dan isi:
   ```
   BOT_TOKEN=your_telegram_bot_token
   GEMINI_API_KEY=your_gemini_api_key
   ```
4. Jalankan:
   ```bash
   python bot.py
   ```

## Commands

### Admin
| Command | Fungsi |
|---------|--------|
| `/warn` (reply) | Beri warning |
| `/unwarn` (reply) | Hapus 1 warning |
| `/warnings` (reply) | Cek warning user |
| `/mute` (reply) `<menit>` | Mute sementara |
| `/unmute` (reply) | Unmute user |
| `/ban` (reply) | Ban permanent |
| `/unban` (reply) | Unban user |
| `/kick` (reply) | Kick dari grup |

### Config
| Command | Fungsi |
|---------|--------|
| `/settings` | Lihat config grup |
| `/setwarn <n>` | Set batas warning (1-20) |
| `/toggleusername` | Toggle wajib username |
| `/toggleai` | Toggle AI moderation (semua) |
| `/toggle <kategori>` | Toggle per kategori (spam/toxic/sara/promo) |
| `/setlog <channel_id>` | Set channel log |

## Tech Stack

- Python 3.11+
- python-telegram-bot v22
- Google Gemini 2.5 Flash (via google-genai)
- SQLite (aiosqlite)

"""
config.py — Environment variables / configuration
Saari settings yahan se aati hain (Render dashboard ya local .env file se).
"""

import logging
import os
import secrets

try:
    from dotenv import load_dotenv
    # Local development ke liye .env file (agar hai) load karo.
    # Render par env vars dashboard se aate hain, dotenv hona zaroori nahi.
    load_dotenv()
except ImportError:
    pass

log = logging.getLogger(__name__)


def _parse_ids(raw: str) -> set:
    """'123, 456' jaise string ko {123, 456} set me convert karo."""
    return {int(x) for x in raw.replace(" ", "").split(",") if x.isdigit()}


# ── Zaroori credentials ────────────────────────────────────────────────
API_ID: int = int(os.getenv("API_ID", "0") or 0)
API_HASH: str = os.getenv("API_HASH", "").strip()
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()

# ── Access control ─────────────────────────────────────────────────────
# Comma-separated Telegram user IDs. Khali chhoda to bot public ho jayega!
AUTH_USERS: set = _parse_ids(os.getenv("AUTH_USERS", ""))

# ── Link security ──────────────────────────────────────────────────────
# Har link me HMAC hash lagta hai ( SECRET_KEY se banta hai ).
# Set nahi kiya to har restart par naya random key banega aur purane
# saare links mar jayenge — isliye Render par YE HAMESHA SET KARO.
SECRET_KEY: str = os.getenv("SECRET_KEY", "").strip()

# ── Public URL ─────────────────────────────────────────────────────────
# Render par: https://<service-name>.onrender.com  (aakhri / ke bina)
BASE_URL: str = os.getenv("BASE_URL", "").strip().rstrip("/")

# ── Optional: log channel ──────────────────────────────────────────────
# Set kiya to har file pehle is channel me forward hogi aur links us
# message se banenge (links user ki chat delete hone ke baad bhi chalenge).
# Channel ID (jaise -100xxxxxxxxxx) ya @username dono chalega.
BIN_CHANNEL: str = os.getenv("BIN_CHANNEL", "").strip()

# ── Server ─────────────────────────────────────────────────────────────
PORT: int = int(os.getenv("PORT", "10000") or 10000)


def validate() -> None:
    """Bot start hone se pehle zaroori vars check karo."""
    global SECRET_KEY

    missing = []
    if not API_ID:
        missing.append("API_ID")
    if not API_HASH:
        missing.append("API_HASH")
    if not BOT_TOKEN:
        missing.append("BOT_TOKEN")

    if missing:
        raise SystemExit(
            "\n[CONFIG ERROR] Ye environment variables missing hain: "
            + ", ".join(missing)
            + "\nREADME.md ke 'Setup' section ko padho aur Render dashboard / .env me set karo."
        )

    if not AUTH_USERS:
        log.warning(
            "AUTH_USERS khali hai — bot PUBLIC hai, koi bhi use kar sakta hai. "
            "Access limited rakhna hai to apne user IDs comma-separated set karo."
        )

    if not SECRET_KEY:
        # Fallback: random key (har boot par badal jayegi)
        SECRET_KEY = secrets.token_hex(16)
        log.warning(
            "SECRET_KEY set nahi hai — temporary random key use ho rahi hai. "
            "Bot restart hone par purane saare stream links band ho jayenge!"
        )

    if not BASE_URL:
        log.warning(
            "BASE_URL set nahi hai — links relative banenge jo Telegram me "
            "sahi nahi khulenge. Render par https://<app-name>.onrender.com set karo."
        )

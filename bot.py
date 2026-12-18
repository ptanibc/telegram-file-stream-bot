"""
bot.py — Telegram File Stream Bot
=================================
Koi bhi file bhejo (2 GB tak) aur turant:
  * ▶️ Watch page  (browser me video/audio player)
  * ⬇️ High-speed download link
  * 📺 VLC stream link

Stack: Pyrogram (MTProto) + aiohttp web server — Render free tier ready.

Chalane ke liye:  python bot.py   (env vars set karke — README.md padho)
"""

import asyncio
import html as html_mod
import logging
import re
import urllib.parse
from string import Template

from aiohttp import web
from pyrogram import Client, idle, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
)

import config
import streamer
from streamer import MediaInfo, human_size, make_hash, verify_hash

log = logging.getLogger("bot")

# Pyrogram 2.2+: link preview disable karne ka naya tarika
# (purana `disable_web_page_preview=True` kwarg hata diya gaya hai — TypeError deta tha)
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)

# ── Access control ─────────────────────────────────────────────────────
AUTH_FILTER = filters.user(list(config.AUTH_USERS)) if config.AUTH_USERS else filters.all

FILE_FILTER = (
    filters.document
    | filters.video
    | filters.audio
    | filters.photo
    | filters.animation
)


# ── Chhote helpers ─────────────────────────────────────────────────────
def _urls(info: MediaInfo) -> dict:
    """Ek file ke saare links banao (HMAC hash protected).

    Sandbox preview gateway deep paths (/watch/...) reliably route nahi
    karta — isliye links query-param form me hain (/?v=..., /?s=...).
    Ye Render jaise hosts par bhi bilkul waise hi chalte hain.
    """
    h = make_hash(info.chat_id, info.message_id)
    base = config.BASE_URL
    token = f"{info.chat_id}.{info.message_id}.{h}"
    name = urllib.parse.quote(info.file_name, safe="")
    stream = f"{base}/?s={token}&n={name}"
    return {
        "watch": f"{base}/?v={token}",
        "stream": stream,
        "dl": f"{base}/?s={token}&n={name}&dl=1",
        "vlc": "vlc://" + stream,
    }


def _disposition(mode: str, filename: str) -> str:
    """RFC 5987 safe Content-Disposition header."""
    fallback = filename.encode("ascii", "ignore").decode().replace('"', "").replace("\\", "")
    fallback = fallback or "file"
    quoted = urllib.parse.quote(filename, safe="")
    return f'{mode}; filename="{fallback}"; filename*=UTF-8\'\'{quoted}'


def parse_range(header: str, size: int):
    """HTTP Range header parse karo → (start, end) | None | 'invalid'."""
    if not header or not size or "," in header:
        return None
    m = re.match(r"^bytes=(\d*)-(\d*)$", header.strip())
    if not m or (not m.group(1) and not m.group(2)):
        return None
    if m.group(1):
        start = int(m.group(1))
        end = int(m.group(2)) if m.group(2) else size - 1
    else:  # bytes=-N → last N bytes
        start = max(0, size - int(m.group(2)))
        end = size - 1
    if start > end or start >= size:
        return "invalid"
    return start, min(end, size - 1)


def json_error(status: int, message: str) -> web.Response:
    return web.json_response({"ok": False, "error": message}, status=status)


def sync_base_url(request: web.Request) -> None:
    """Proxy/gateway ke forwarded headers se BASE_URL auto-correct karo.

    ZCode Sites / preview jaise reverse proxies ke peeche Host header
    internal hota hai — asli public host X-Forwarded-Host me aata hai aur
    scheme X-Forwarded-Proto me. Pehli external request par BASE_URL wahi
    ho jata hai — iske baad ke saare links public URL se banenge.
    """
    host = (
        request.headers.get("X-Forwarded-Host")
        or request.headers.get("Host")
        or ""
    ).strip().lower()
    if not host or host.split(":")[0] in ("127.0.0.1", "localhost", "0.0.0.0"):
        return
    scheme = (request.headers.get("X-Forwarded-Proto") or "https").strip()
    url = f"{scheme}://{host}"
    if url != config.BASE_URL:
        config.BASE_URL = url
        log.info("BASE_URL auto-update: %s (forwarded headers se)", url)


# ── Telegram handlers ──────────────────────────────────────────────────
async def start_handler(client: Client, message: Message):
    uid = message.from_user.id if message.from_user else "?"
    auth_line = (
        "✅ Aap **allowed users** me ho — files bhej sakte ho."
        if not config.AUTH_USERS or uid in config.AUTH_USERS
        else "⛔ Aap allowed list me **nahi** ho. Apni ID admin ko do."
    )
    await message.reply_text(
        f"👋 **Welcome!**\n\n"
        f"Ye bot kisi bhi Telegram file ka **instant Stream + Download link** "
        f"banata hai — browser me watch karo ya **VLC** me chalao.\n\n"
        f"**Kaise use karein:**\n"
        f"• Koi bhi file bhejo (video, audio, document — 2 GB tak)\n"
        f"• Turant links milenge: watch page, fast download aur VLC link\n\n"
        f"🆔 Aapki ID: `{uid}`\n{auth_line}",
        link_preview_options=NO_PREVIEW,
    )


async def help_handler(client: Client, message: Message):
    await message.reply_text(
        "**ℹ️ Help**\n\n"
        "• Koi file bhejo → links milenge (watch / download / VLC)\n"
        "• `/id` → apni Telegram ID dekho\n"
        "• Links private hote hain (HMAC-protected) — sirf allowed users ki files "
        "process hoti hain, par link jo bhi rakhega wo use kar sakta hai\n"
        "• Browser: link khulo, player me seek bhi kar sakte ho\n"
        "• VLC: link copy karo → Media → Open Network Stream → paste → Play",
        link_preview_options=NO_PREVIEW,
    )


async def id_handler(client: Client, message: Message):
    uid = message.from_user.id if message.from_user else message.chat.id
    await message.reply_text(f"🆔 Aapki Telegram ID: `{uid}`")


async def file_handler(client: Client, message: Message):
    """File aane par link banao aur buttons ke saath reply karo."""
    try:
        info = MediaInfo.from_message(message)
        urls = _urls(info)

        text = (
            f"✅ **Link Ready!**\n\n"
            f"📁 File: `{info.file_name}`\n"
            f"📦 Size: **{human_size(info.file_size)}**\n\n"
            f"▶️ **Watch & Stream** ya ⬇️ **Download** button dabao.\n\n"
            f"📺 **VLC ke liye** ye link copy karo:\n"
            f"`{urls['stream']}`"
        )
        if config.BASE_URL.startswith(("http://localhost", "http://127.0.0.")):
            text += (
                "\n\n⚠️ **Ek baar web page kholo** (preview panel), phir agla file "
                "bhejo — links public URL se ban jayenge."
            )
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("▶️ Watch & Stream", url=urls["watch"]),
                    InlineKeyboardButton("⬇️ Fast Download", url=urls["dl"]),
                ]
            ]
        )
        await message.reply_text(text, reply_markup=kb, link_preview_options=NO_PREVIEW)
    except Exception:
        log.exception("File process karne me error")
        await message.reply_text(
            "❌ Link banate waqt error aaya. Thodi der baad dobara try karo."
        )


# ── Web pages ──────────────────────────────────────────────────────────
PAGE_CSS = """
:root{--bg:#0f1117;--card:#181d27;--line:#252c3b;--accent:#4f8cff;--txt:#e8eaf0;--mut:#98a2b8}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--txt);font-family:system-ui,-apple-system,'Segoe UI',Roboto,'Noto Sans',sans-serif}
.wrap{max-width:760px;margin:0 auto;padding:clamp(16px,4vw,36px)}
.tag{color:var(--accent);font-size:clamp(.78rem,3vw,.9rem);font-weight:600;letter-spacing:.08em;text-transform:uppercase}
h1{font-size:clamp(1.1rem,4.6vw,1.6rem);line-height:1.35;word-break:break-word;margin:.4em 0 .3em}
.meta{color:var(--mut);font-size:clamp(.82rem,3vw,.95rem)}
video,audio,img.preview{width:100%;max-width:100%;border-radius:14px;background:#000;margin:18px 0 4px;display:block}
.btns{display:flex;flex-wrap:wrap;gap:10px;margin:20px 0}
.btn{flex:1 1 180px;min-height:48px;display:flex;align-items:center;justify-content:center;gap:8px;padding:12px 18px;border-radius:12px;font-weight:600;font-size:clamp(.9rem,3vw,1rem);text-decoration:none;cursor:pointer;border:1px solid transparent;text-align:center}
.btn.primary{background:var(--accent);color:#fff}
.btn.ghost{border-color:var(--line);color:var(--txt);background:var(--card)}
button.btn{font-family:inherit}
.tip{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px;font-size:clamp(.85rem,3vw,.95rem);line-height:1.7;margin-top:8px}
.tip code{background:#0b0e14;border:1px solid var(--line);border-radius:6px;padding:2px 6px;word-break:break-all;display:block;margin-top:8px}
footer{margin-top:28px;text-align:center;color:var(--mut);font-size:.82rem}
footer a{color:var(--accent);text-decoration:none}
ul.f{line-height:1.9;color:var(--mut)}
@media(max-width:640px){.btns{flex-direction:column}}
"""

PAGE_TEMPLATE = Template(
    """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>$TITLE</title>
<style>$CSS</style>
</head><body><div class="wrap">
$BODY
<footer>Powered by <a href="https://t.me/$BOT">@$BOT</a> • High-Speed Telegram File Stream</footer>
</div>
<script>
(function(){var u="$STREAMURL";var b=document.getElementById('copy');
if(b){b.onclick=function(){navigator.clipboard.writeText(u).then(function(){b.textContent='✅ Copied!';},function(){window.prompt('Link:',u);});};}
})();
</script>
</body></html>"""
)


def _player_block(info: MediaInfo, stream_url: str) -> str:
    mime = info.mime_type or ""
    if mime.startswith("video/"):
        return f'<video controls preload="metadata" src="{stream_url}"></video>'
    if mime.startswith("audio/"):
        return f'<audio controls preload="metadata" src="{stream_url}"></audio>'
    if mime.startswith("image/"):
        return f'<img class="preview" src="{stream_url}" alt="{html_mod.escape(info.file_name)}">'
    return (
        '<div class="tip" style="text-align:center;font-size:1.6rem;padding:26px">'
        "📦<br><span style=\"font-size:.95rem\">Is file ka in-browser preview nahi hai — "
        "neeche se <b>Download</b> karo.</span></div>"
    )


def render_watch_page(info: MediaInfo, urls: dict, bot_username: str) -> str:
    body = (
        f'<div class="tag">🎬 Stream Page</div>'
        f"<h1>{html_mod.escape(info.file_name)}</h1>"
        f'<div class="meta">{human_size(info.file_size)} • {html_mod.escape(info.mime_type)}</div>'
        f"{_player_block(info, urls['stream'])}"
        '<div class="btns">'
        f"<a class=\"btn primary\" href=\"{urls['dl']}\">⬇️ Download</a>"
        f"<a class=\"btn ghost\" href=\"{urls['vlc']}\">📺 Open in VLC</a>"
        "<button class=\"btn ghost\" id=\"copy\">📋 Copy Link</button>"
        "</div>"
        "<div class=\"tip\">📺 <b>VLC me chalane ka tarika:</b> VLC kholo → "
        "<b>Media → Open Network Stream</b> (Ctrl+N) → link paste karo → Play. "
        "Mobile me: VLC app → <b>⋮ / + → Network Stream</b> → paste karo."
        f"<code>{urls['stream']}</code></div>"
    )
    return PAGE_TEMPLATE.substitute(
        TITLE=html_mod.escape(info.file_name),
        CSS=PAGE_CSS,
        BODY=body,
        BOT=bot_username,
        STREAMURL=urls["stream"],
    )


def render_index_page(bot_username: str) -> str:
    body = (
        '<div class="tag">⚡ Telegram File Stream Bot</div>'
        "<h1>Files bhejo — instant stream &amp; download links pao</h1>"
        '<ul class="f">'
        "<li>🎬 Browser me seedha video/audio <b>watch</b> karo (seek support)</li>"
        "<li>⬇️ <b>High-speed download</b> — 1 GB file bhi minutes me</li>"
        "<li>📺 VLC / MX Player me <b>network stream</b> chalega</li>"
        "<li>📦 2 GB tak ki files — download kiye bina direct stream</li>"
        "</ul>"
        '<div class="tip">Bot ko Telegram par kholo: <a href="https://t.me/'
        f'{bot_username}"> @{bot_username}</a> — koi file bhejo, link mil jayega.</div>'
    )
    return PAGE_TEMPLATE.substitute(
        TITLE="Telegram File Stream Bot",
        CSS=PAGE_CSS,
        BODY=body,
        BOT=bot_username,
        STREAMURL="",
    )


def render_error_page(title: str, msg: str, bot_username: str) -> str:
    body = f'<div class="tag">❌ {title}</div><h1>{html_mod.escape(msg)}</h1>'
    return PAGE_TEMPLATE.substitute(
        TITLE=title, CSS=PAGE_CSS, BODY=body, BOT=bot_username, STREAMURL=""
    )


# ── Web handlers ───────────────────────────────────────────────────────
async def handle_index(request: web.Request) -> web.StreamResponse:
    """Landing page + saare query-param routes.

    Sandbox preview gateway sirf "/" route karta hai (deep paths 400 dete
    hain), isliye watch/stream sab kuch query params se hote hain:
      /?v=<chat>.<msg>.<hash>           → watch page
      /?s=<chat>.<msg>.<hash>&n=<naam>  → stream (player/VLC)
      /?s=...&dl=1                      → download
    """
    sync_base_url(request)
    if request.query.get("v") or request.query.get("s"):
        return await _serve_query(request)
    return web.Response(
        text=render_index_page(request.app["bot_username"]),
        content_type="text/html",
    )


def _parse_token(raw: str):
    """'-100123.42.abcdef0123456789' → (chat_id, msg_id, hash) | None."""
    parts = (raw or "").split(".")
    if len(parts) != 3:
        return None
    try:
        return int(parts[0]), int(parts[1]), parts[2]
    except ValueError:
        return None


async def _load_query_info(request: web.Request):
    """Query token verify karo + file info lao. (err, info) tuple return karta hai."""
    tok = _parse_token(request.query.get("v") or request.query.get("s") or "")
    if not tok:
        return json_error(400, "Bad link format"), None
    chat_id, msg_id, h = tok
    if not verify_hash(chat_id, msg_id, h):
        return json_error(403, "Invalid link token"), None
    try:
        info = await streamer.get_media_info(request.app["client"], chat_id, msg_id)
    except ValueError as e:
        return json_error(404, str(e)), None
    return None, info


async def _serve_query(request: web.Request) -> web.StreamResponse:
    """?v= → watch page, ?s= → stream/download."""
    if request.query.get("v"):
        err, info = await _load_query_info(request)
        if err:
            return web.Response(
                text=render_error_page(
                    "Link Error", "Link galat hai ya file delete ho gayi.",
                    request.app["bot_username"],
                ),
                status=err.status,
                content_type="text/html",
            )
        urls = _urls(info)
        return web.Response(
            text=render_watch_page(info, urls, request.app["bot_username"]),
            content_type="text/html",
        )

    err, info = await _load_query_info(request)
    if err:
        return err
    return await _serve_media(request, info, request.query.get("dl") == "1")


async def handle_health(request: web.Request) -> web.Response:
    sync_base_url(request)
    return web.json_response({"ok": True, "status": "alive"})


async def _load_info(request: web.Request):
    """Link verify karo + file info lao. (response, info) tuple return karta hai."""
    try:
        chat_id = int(request.match_info["chat_id"])
        msg_id = int(request.match_info["msg_id"])
    except ValueError:
        return json_error(400, "Bad link format"), None

    if not verify_hash(chat_id, msg_id, request.match_info["h"]):
        return json_error(403, "Invalid link token"), None

    try:
        info = await streamer.get_media_info(request.app["client"], chat_id, msg_id)
    except ValueError as e:
        return json_error(404, str(e)), None
    return None, info


async def handle_watch(request: web.Request) -> web.Response:
    sync_base_url(request)
    err, info = await _load_info(request)
    if err:
        msg = "Link galat hai ya file delete ho gayi."
        return web.Response(
            text=render_error_page("Link Error", msg, request.app["bot_username"]),
            status=err.status,
            content_type="text/html",
        )
    urls = _urls(info)
    return web.Response(
        text=render_watch_page(info, urls, request.app["bot_username"]),
        content_type="text/html",
    )


async def _serve_media(request: web.Request, info: MediaInfo, as_attachment: bool) -> web.StreamResponse:
    """File ko HTTP response me stream karo (Range/seek support ke saath)."""
    size = info.file_size

    rng = parse_range(request.headers.get("Range"), size)
    if rng == "invalid":
        resp = web.Response(status=416)
        resp.headers["Content-Range"] = f"bytes */{size}"
        return resp

    resp = web.StreamResponse()
    resp.headers["Content-Type"] = info.mime_type
    resp.headers["Accept-Ranges"] = "bytes"
    resp.headers["Content-Disposition"] = _disposition(
        "attachment" if as_attachment else "inline", info.file_name
    )

    if rng:
        start, end = rng
        resp.set_status(206)
        resp.headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        resp.headers["Content-Length"] = str(end - start + 1)
    elif size:
        start, end = 0, size - 1
        resp.set_status(200)
        resp.headers["Content-Length"] = str(size)
    else:  # size unknown → poora file stream karo
        start, end = 0, (1 << 62) - 1
        resp.set_status(200)

    await resp.prepare(request)
    try:
        async for chunk in streamer.iter_range(request.app["client"], info, start, end):
            await resp.write(chunk)
        await resp.write_eof()
    except (ConnectionResetError, asyncio.CancelledError):
        log.debug("Client ne stream rok di (pause/close) — normal hai")
    except Exception:
        log.exception("Stream ke beech error (file: %s)", info.file_name)
    return resp


async def handle_stream(request: web.Request) -> web.StreamResponse:
    """Purana path-style route (/stream/..., /dl/...) — Render jaise hosts ke liye."""
    sync_base_url(request)
    err, info = await _load_info(request)
    if err:
        return err
    return await _serve_media(
        request, info, request.path.startswith("/dl/") or request.query.get("dl") == "1"
    )


def create_app(client=None, bot_username: str = "this_bot") -> web.Application:
    app = web.Application()
    app["client"] = client
    app["bot_username"] = bot_username
    app.router.add_get("/", handle_index)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/watch/{chat_id}/{msg_id}/{h}", handle_watch)
    app.router.add_get("/stream/{chat_id}/{msg_id}/{h}/{filename}", handle_stream)
    app.router.add_get("/dl/{chat_id}/{msg_id}/{h}/{filename}", handle_stream)
    return app


# ── Main ───────────────────────────────────────────────────────────────
async def main():
    config.validate()

    bot = Client(
        "file-stream-bot",
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        bot_token=config.BOT_TOKEN,
        workers=8,
        sleep_threshold=10,
        in_memory=True,
        max_concurrent_transmissions=20,  # ek saath kai HTTP streams parallel
    )
    bot.add_handler(MessageHandler(start_handler, filters.command("start") & AUTH_FILTER))
    bot.add_handler(MessageHandler(help_handler, filters.command("help") & AUTH_FILTER))
    bot.add_handler(MessageHandler(id_handler, filters.command("id")))
    bot.add_handler(MessageHandler(file_handler, FILE_FILTER & AUTH_FILTER))

    await bot.start()
    username = (bot.me.username if bot.me else None) or "this_bot"

    app = create_app(bot, username)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", config.PORT)
    await site.start()
    log.info(
        "Bot ready ✅  web: 0.0.0.0:%s | base_url: %s | auth_users: %s",
        config.PORT,
        config.BASE_URL or "(BASE_URL set nahi hai!)",
        len(config.AUTH_USERS) or "PUBLIC",
    )
    try:
        await idle()
    finally:
        await runner.cleanup()
        await bot.stop()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    asyncio.run(main())

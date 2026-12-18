# ⚡ Telegram File Stream Bot

Telegram par koi bhi file bhejo (video, audio, document — **2 GB tak**) aur turant pao:

- ▶️ **Watch page** — browser me seedha video/audio player (seek support ke saath)
- ⬇️ **High-speed download link** — file direct Telegram se stream hoti hai, bot pehle poora download nahi karta
- 📺 **VLC link** — VLC / MX Player me "Network Stream" se chalao

Bot **Pyrogram (MTProto)** + **aiohttp web server** par bana hai aur **Render free tier** ke liye ready hai.

---

## 📁 Files in repo

| File | Kaam |
|---|---|
| `bot.py` | Bot + web server + player page (sab kuch yahi chalata hai) |
| `streamer.py` | High-speed streaming engine (1 MB chunks, prefetch pipeline) |
| `config.py` | Environment variables padhta hai |
| `requirements.txt` | Python dependencies |
| `render.yaml` | Render blueprint (one-click deploy) |
| `.env.example` | Local development ke liye sample config |

---

## 🛠 Step 0 — Ye cheezein pehle ready karo

1. [Telegram account](https://telegram.org) (obviously 😄)
2. [GitHub account](https://github.com) — repo upload karne ke liye
3. [Render account](https://render.com) — GitHub se login karo (free)

---

## 🪪 Step 1 — `api_id` aur `api_hash` lo (my.telegram.org)

1. **my.telegram.org** kholo → apna phone number daalo → Telegram par aaya login code daalo.
2. **"API development tools"** par click karo.
3. *"Create new application"* form bharo:
   - **App title**: `FileStream` (kuch bhi)
   - **Short name**: `filestream` (kuch bhi)
   - **Platform**: Desktop
   - Baaki fields default rehne do → **Create**.
4. Screen par **App api_id** (number) aur **App api_hash** (lambi string) mil jayegi — dono copy kar lo.

> ⚠️ `api_hash` kabhi kisi ko share mat karo.

---

## 🤖 Step 2 — Bot token lo (@BotFather)

1. Telegram me **@BotFather** kholo → `/newbot` bhejo.
2. Bot ka naam do (jaise `My File Stream Bot`).
3. Username do (jaise `mystream_files_bot` — end me `bot` hona zaroori hai).
4. BotFather ek **token** dega — jaise `1234567890:AAHfk2...` — copy kar lo.

---

## 🆔 Step 3 — Apni Telegram ID nikalo (AUTH_USERS ke liye)

Bot ko sirf aap (aur jo log aap list me daalo) use karne denge. IDs chahiye:

1. Telegram me **@userinfobot** ya **@.getRawInfo bot** kholo → koi message bhejo → wo aapki numeric **ID** (jaise `5123456789`) dega.
2. Ye ID `AUTH_USERS` me daalni hai. Zyada users: comma se alag karo → `5123456789,9123456789`

---

## 🔑 Step 4 — SECRET_KEY banao

Ye key links ko unguessable banati hai. Terminal/kholicmd me:

```bash
python3 -c "import secrets; print(secrets.token_hex(16))"
```

Jo string aaye wo copy kar lo. (Koi bhi random 32+ character string chalega.)

---

## 📤 Step 5 — GitHub repo upload karo

1. GitHub par **New repository** banao (Private rakhna better hai).
2. Is folder ki **saari files** upload karo: `bot.py`, `streamer.py`, `config.py`, `requirements.txt`, `render.yaml`, `.gitignore` (`.env.example` upload karna optional hai).
3. Commit kar do.

> ⚠️ **`.env` file ya BOT_TOKEN kabhi repo me push mat karo!**

---

## 🚀 Step 6 — Render par deploy karo

### Tarika A — Blueprint (sabse aasan)

1. Render dashboard → **New +** → **Blueprint** → apna repo select karo.
2. `render.yaml` auto-padha jayega (Python 3.10, build/start commands sab set).
3. Env vars ki values bharo (table neeche) → **Apply** → Deploy start ho jayega.

### Tarika B — Manual

1. Render → **New +** → **Web Service** → repo connect karo.
2. Settings:
   - **Runtime**: Python
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `python bot.py`
   - **Health Check Path**: `/health`
3. **Environment** section me ye vars add karo:

| Variable | Value | Example |
|---|---|---|
| `API_ID` | Step 1 ka number | `1234567` |
| `API_HASH` | Step 1 ki hash | `01234567...` |
| `BOT_TOKEN` | Step 2 ka token | `1234567890:AA...` |
| `AUTH_USERS` | Step 3 ki IDs | `5123456789` |
| `SECRET_KEY` | Step 4 ki string | `c81ad3f9...` |
| `BASE_URL` | **Pehle service ka naam set karo**, phir `https://<usi-naam>.onrender.com` | `https://tg-file-stream-bot.onrender.com` |
| `BIN_CHANNEL` | *Optional* — log channel ki ID ya @username | `-1001234567890` |
| `PYTHON_VERSION` | `3.10.14` | (tgcrypto ke ready wheels ke liye) |

4. **Create Web Service** → deploy logs me `Bot ready ✅` dikhega.
5. Apne bot ko Telegram par `/start` bhejo — reply aayega to sab sahi hai ✅

> 💡 **BASE_URL ka rule:** Render par service *name* = URL. Service ko pehle hi `tg-file-stream-bot` jaisa naam do, phir `BASE_URL=https://tg-file-stream-bot.onrender.com` set karo. Deploy ke baad URL dashboard par confirm kar lena.

---

## 📲 Step 7 — Use kaise karein

1. Apne bot ko kholo → **koi file bhejo** (2 GB tak).
2. Bot turant reply karega:
   - **▶️ Watch & Stream** button → browser me player khulega
   - **⬇️ Fast Download** button → direct download
   - Message me **VLC link** code block me hoga
3. Jo bhi link kisi ko do, wahi file stream/download hoga.

## 📺 VLC me chalane ka tarika

**Desktop:**
1. Link copy karo (bot ka message ya watch page ka 📋 Copy Link button)
2. VLC → **Media → Open Network Stream** (`Ctrl+N`)
3. Link paste karo → **Play**

**Mobile:**
1. VLC app kholo → **⋮ (menu) → + / Network Stream** (iOS me: Share se "Open in VLC")
2. Link paste → Play

> VLC me seek (aage/peeche) bhi chalega — Range requests support hain.

---

## ⚙️ Kaam kaise karta hai (tech notes)

- File **kabhi disk par download nahi hoti**. Web request aate hi bot Telegram se `upload.GetFile` ke **1 MB chunks** maangta hai aur seedha HTTP response me likhta hai.
- **Prefetch pipeline**: ek chunk browser ko ja raha hota hai, agla already Telegram se aa raha hota hai — isliye speed tight rehti hai.
- **TgCrypto** (C library) MTProto encryption 10-100x fast karta hai — `requirements.txt` me hai.
- Har link me **HMAC hash** hota hai (`SECRET_KEY` se) — bina key ke koi link guess nahi kar sakta.
- **BIN_CHANNEL** (optional) set karoge to har file pehle us channel me forward hogi aur links wahan se banenge — fayda: agar user apni chat ki message delete kar de, links **phir bhi chalte rahenge**.

## ❓ FAQ

**Q: Bot ekdum se reply karna band kar deta hai!**
A: Render **free tier** par service 15 min inactive rehne ke baad so jati hai. Koi link (HTTP request) khulte hi service 1 minute me jaag jati hai — par Telegram par bheji gayi nayi files ka reply tabhi aayega jab service jaag rahi ho. Free me iska fix: [cron-job.org](https://cron-job.org) se har 10 min me apne `BASE_URL/health` par ek GET request schedule kar do (keep-alive). Serious use ke liye Render paid plan.

**Q: Kitni badi file chalegi?**
A: Telegram bots MTProto ke through **2 GB tak** ki files receive kar sakte hain (Bot API ke 20 MB limit se ye bot bind nahi hai kyunki wo raw MTProto use karta hai).

**Q: Speed kitni milti hai?**
A: Telegram DC + Render region par depend karta hai; generally 10-50 MB/s download. Single stream me bot ka khud ka download koi overhead nahi — direct pipe hai.

**Q: Links restart ke baad bhi chalte hain?**
A: Haan, jab tak `SECRET_KEY` same hai (isliye Render env me set karna zaroori hai).

**Q: Kya sab log meri files dekh sakte hain?**
A: Bot sirf `AUTH_USERS` ki files process karta hai, par jo link ban chuka hai wo **jo bhi rakhe** use kar sakta hai (jaise Google Drive ka "anyone with link"). Private files ke links public share mat karo.

---

## 🔧 Troubleshooting

| Problem | Fix |
|---|---|
| `API_ID_INVALID` / start hi nahi hota | `API_ID`/`API_HASH` dobara check karo (copy-paste me space na ho) |
| Bot reply nahi karta | Render logs dekho; `AUTH_USERS` me apni sahi numeric ID hai? Bot ko /start bhejo |
| `BASE_URL` warning in logs | `BASE_URL` set karo warna Telegram buttons me link khulega hi nahi |
| Watch page khulti hai par video nahi chalti | `BASE_URL` https hai? Browser mixed-content block karta hai (http link https page me nahi chalega) |
| Links deploy ke baad kaam nahi karte | `SECRET_KEY` badla? Naya key = purane links dead. Wapas purana set karo ya naye links banao |
| `tgcrypto` build fail | `PYTHON_VERSION=3.10.14` set hai? (wheels available hain). Ho nahi raha to requirements se tgcrypto hata do — bot chalega, bas slow |
| Deploy "exceeded memory" | Bade albums/crowd use me workers kam karo — `bot.py` me `workers=8` → `4` |

---

## ⚖️ Disclaimer

Ye personal use ke liye hai. Render free tier ke limits (sleep, bandwidth) follow karo aur Telegram TOS ka dhyan rakho — copyright material ke public distribution me use mat karo.

# Campus Brain v2
### Collaborative Campus Intelligence — Decentralized P2P Learning Ecosystem

**FastAPI + Telethon (Telegram as infinite cloud storage) + MongoDB + Gemini AI**

---

## What's Inside

| Feature | Description |
|---|---|
| 📚 **Notes Library** | Upload PDFs, images, text files. Files stored in Telegram (unlimited, free). AI auto-generates summary, key topics, exam questions |
| ❓ **Q&A Hub** | Ask questions, get an instant Gemini AI answer, peers upvote/downvote |
| 🤖 **Private AI Tutor** | Per-user, per-question chat with Gemini — context-aware using your uploaded notes |
| 📹 **Study Sessions** | Schedule Google Meet study sessions visible to all students |
| 👥 **Study Groups** | WhatsApp-style group chat with real-time WebSockets, file sharing via Telegram |
| 🏆 **Leaderboard** | Reputation-ranked contributors with note/question/answer counts |
| 🔍 **Smart Search** | Hybrid keyword + semantic (cosine similarity) search across notes & questions |
| 📦 **Telegram Storage** | All uploaded files (notes, group files) stored in a private Telegram channel using MTProto — bypasses the 50 MB Bot API limit, supports up to 2 GB per file |

---

## Architecture

```
Browser  ──→  FastAPI (Python)  ──→  Telegram DC5 (via Telethon MTProto)
                  │                        ↑  upload/download streams
                  └──→  MongoDB          (metadata only stored in Mongo)
                  └──→  Gemini AI        (summaries, Q&A, chatbot)
```

---

## Quick Start

### Prerequisites

- Python 3.11+
- MongoDB (local or Atlas)
- A Telegram account

---

### Step 1 — Get Telegram Credentials

1. Go to **https://my.telegram.org** → Log In → **API development tools**
2. Create an app → copy `api_id` and `api_hash`

### Step 2 — Create a Private Storage Channel

1. In Telegram, create a new **Private Channel** (not a group)
2. Get its numeric ID by forwarding any message from it to `@userinfobot`
   - Looks like: `-1001234567890`

### Step 3 — Generate a StringSession (run once on your LOCAL machine)

```bash
pip install telethon
python generate_session.py
```

Enter your `api_id` and `api_hash`, verify via SMS. Copy the long string output — this is your `TELEGRAM_STRING_SESSION`.

### Step 4 — Configure Environment

```bash
cp .env.example .env
```

Edit `.env`:

```env
TELEGRAM_API_ID=12345678
TELEGRAM_API_HASH=abcdef1234567890abcdef1234567890
TELEGRAM_STRING_SESSION=1BVtsOKABu...   ← from generate_session.py
TELEGRAM_STORAGE_CHANNEL=-1001234567890

MONGO_URI=mongodb://localhost:27017
MONGO_DB_NAME=campus_brain

GEMINI_API_KEY=AIzaSy...    ← from https://aistudio.google.com/app/apikey

SECRET_KEY=your-random-64-char-hex-string
```

Generate `SECRET_KEY`:
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

### Step 5 — Install & Run

**Option A — Without Docker (development)**

```bash
# Create virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt cryptg   # cryptg gives ~4× faster Telegram AES

# Seed demo data (optional but recommended)
python seed.py

# Start the server
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

Open **http://localhost:8000** in your browser.

**Option B — With Docker**

```bash
# Make sure .env is configured first
docker compose up -d

# Seed demo data
docker exec campus_brain_api python seed.py
```

---

## Demo Logins

After seeding, these roll numbers work immediately:

| Roll Number | Name | Branch |
|---|---|---|
| CS21B001 | Aarav Sharma | CSE |
| CS21B002 | Diya Patel | CSE |
| CS21B003 | Rohan Iyer | CSE |
| EC21B010 | Priya Reddy | ECE |

Or enter any new roll number to create a fresh account.

---

## API Reference

| Method | Path | Description |
|---|---|---|
| POST | `/api/auth` | Login / create account |
| GET | `/api/auth` | Get current user |
| DELETE | `/api/auth` | Logout |
| GET | `/api/notes` | List notes (optional `?subject=`) |
| POST | `/api/notes/upload` | Upload note + file → Telegram |
| GET | `/api/notes/{id}/download` | Stream file from Telegram |
| GET | `/api/questions` | List all questions |
| POST | `/api/questions` | Create question (triggers AI answer) |
| GET | `/api/questions/{id}` | Get question + answers |
| POST | `/api/questions/{id}/answers` | Post an answer |
| POST | `/api/questions/vote` | Upvote / downvote an answer |
| GET | `/api/chat` | Get AI chat history |
| POST | `/api/chat` | Send message to AI tutor |
| DELETE | `/api/chat` | Clear chat history |
| GET | `/api/sessions` | List study sessions |
| POST | `/api/sessions` | Create session |
| GET | `/api/search` | Hybrid search (notes + questions) |
| GET | `/api/leaderboard` | Top contributors |
| GET | `/api/groups` | List all groups |
| POST | `/api/groups` | Create group |
| GET | `/api/groups/{id}` | Group info + members |
| POST | `/api/groups/{id}/join` | Join group |
| POST | `/api/groups/{id}/leave` | Leave group |
| GET | `/api/groups/{id}/messages` | Get chat history |
| POST | `/api/groups/{id}/messages` | Send text message |
| POST | `/api/groups/{id}/files` | Share file (→ Telegram) |
| WS | `/api/groups/{id}/ws` | Real-time WebSocket chat |
| GET | `/api/groups/my/groups` | Your joined groups |

Full interactive docs at: **http://localhost:8000/docs**

---

## Reputation System

| Action | Points |
|---|---|
| Upload a note | +10 |
| Ask a question | +5 |
| Create a study session | +5 |
| Post an answer | +3 |
| Your answer gets upvoted | +1 |
| Your answer gets downvoted | -1 |

---

## Hosting

### Render.com (free tier)

1. Push to GitHub
2. New Web Service → connect repo
3. Set environment variables in Render dashboard
4. Build command: `pip install -r requirements.txt cryptg`
5. Start command: `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
6. Add a MongoDB Atlas free cluster, set `MONGO_URI`

### VPS with Nginx

```nginx
server {
    listen 443 ssl;
    server_name yourdomain.com;

    ssl_certificate     /etc/letsencrypt/live/yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/yourdomain.com/privkey.pem;

    client_max_body_size 2100m;
    proxy_read_timeout   600s;

    location / {
        proxy_pass         http://127.0.0.1:8000;
        proxy_set_header   Host $host;
        proxy_set_header   X-Real-IP $remote_addr;
        proxy_set_header   Upgrade $http_upgrade;
        proxy_set_header   Connection "upgrade";
        proxy_buffering    off;   # essential for streaming downloads
    }
}
```

```bash
certbot --nginx -d yourdomain.com
```

---

## Notes on Telegram Storage

- Uses Telethon **MTProto** (not Bot API) — supports files up to **2 GB**
- Files are stored as messages in your private Telegram channel
- MongoDB stores only metadata (filename, message_id, mime_type, size)
- Download is streamed chunk-by-chunk — never buffered to disk on the server
- Install `cryptg` for ~4× faster AES encryption: `pip install cryptg`
- The `TELEGRAM_STRING_SESSION` is equivalent to your Telegram login — **keep it secret**

---

## Project Structure

```
campus-brain/
├── backend/
│   ├── main.py              # FastAPI app entry point
│   ├── config.py            # Pydantic settings
│   ├── database.py          # MongoDB async helpers (motor)
│   ├── telegram_client.py   # Telethon MTProto upload/download
│   ├── ai.py                # Gemini AI + local embeddings
│   ├── auth_utils.py        # JWT helpers
│   └── routes/
│       ├── auth.py          # Login / logout
│       ├── notes.py         # Notes CRUD + Telegram upload
│       ├── questions.py     # Q&A + voting + AI chat
│       └── other.py         # Sessions, search, leaderboard, groups
├── frontend/
│   └── index.html           # Single-file SPA (vanilla JS)
├── generate_session.py      # One-time Telegram session generator
├── seed.py                  # Demo data seeder
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── .env.example
```
#   c a m p u s _ b r a i n _ v 2  
 
# STEM Tutor AI — Learning Studio (PWA)

Personal AI STEM tutor for Mathematics, Physics, Computer Science, Chemistry, and Biology built with Streamlit (`st.App` ASGI), custom Shadow DOM components, offline-ready Service Worker + KaTeX reader, and persistent chat memory.

## Features
- **Installable PWA (`pwa_server.py`)**: Full Web App Manifest, versioned Service Worker (`public/sw.js`), custom icon set (`static/icons/`), wake-up splash (`public/waking.html`), and interactive offline read-only viewer (`public/offline.html`) with bundled KaTeX formulas & saved chat browsing.
- **Persistent Chat & Account Memory (`chat_memory.py`, `memory_bridge.py`)**: Dual storage backend supporting local **SQLite** (`data/chat_memory.db`) or hosted **PostgreSQL** (`DATABASE_URL`, e.g., Supabase / Neon), paired with browser `localStorage` offline caching and first sign-in cloud migration.
- **Learning Tools**: Step-by-step LaTeX derivations, multimodal photo follow-ups with char/image budget management, practice hint ladder, structured MCQ quizzes & flip flashcards, subject progress & mistake tracking, PDF/code uploads, interactive Plotly plots, optional safe Python sandbox, and PDF/HTML/Markdown exports.

## Local Development

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run pwa_server.py --server.port 8506
```

Open `http://localhost:8506`.

## Environment Variables

Configure via `.env` locally or your host's environment panel (never commit secrets):

| Variable | Required | Description |
|---|---|---|
| `GEMINI_API_KEY` | Yes | Google Gemini API key |
| `DATABASE_URL` | Recommended for prod | PostgreSQL connection string (Supabase / Neon / Render Postgres). Uses local SQLite (`data/chat_memory.db`) when unset. |
| `AUTH_SECRET` | Recommended | Secret key used to sign active session tokens (auto-generated in `render.yaml`). |
| `MAX_CONVERSATIONS` | Optional | Soft conversation cap before prompting user cleanup (default `200`, never silently deletes). |
| `GOOGLE_CLIENT_ID` | Optional | Enables optional **Sign in with Google** button when paired with `GOOGLE_CLIENT_SECRET`. |
| `GOOGLE_CLIENT_SECRET` | Optional | Google OAuth client secret for `GOOGLE_CLIENT_ID`. |
| `OAUTH_REDIRECT_URI` | Optional | Redirect URI for Google OAuth (e.g. `https://your-app.onrender.com/`). |
| `PEXELS_API_KEY` | Optional | Optional fallback image search after free Wikimedia Commons API. |
| `UNSPLASH_ACCESS_KEY` | Optional | Optional Unsplash fallback image search (`content_filter=high`). |
| `GOOGLE_CSE_API_KEY` | Optional | Optional Google Programmable Search image fallback (`safe=active`). |
| `GOOGLE_CSE_CX` | Optional | Google Custom Search Engine ID paired with `GOOGLE_CSE_API_KEY`. |
| `BING_SEARCH_KEY` | Optional | Optional Bing Image Search v7 fallback (`safeSearch=Strict`). |

## Deploying to Render (Free Tier)

1. Push your repository to GitHub (connected to `render.yaml` or `Dockerfile`).
2. Add `GEMINI_API_KEY` and your free Postgres `DATABASE_URL` (e.g. Supabase or Neon) in Render Environment Variables so chats and accounts persist across free-tier container sleeps/redeploys.
3. Render starts:
   ```bash
   streamlit run pwa_server.py --server.port $PORT --server.address 0.0.0.0 --server.headless true
   ```
4. **Optional Keep-Alive for Free Tier**: Render free-tier web services spin down after 15 minutes of inactivity. If desired and within your hosting plan's terms of service, an external uptime monitor (e.g. UptimeRobot or Better Stack) can periodically `GET /_stcore/health` (`200 ok`), while `public/sw.js` and `public/waking.html` automatically display a friendly wake-up status page whenever a cold start occurs.

## Running Automated Tests

```powershell
.\venv\Scripts\python.exe -m pytest -q
```

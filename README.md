
# FAXX — AI-Based Social Media Fact Verification & Insight System

**FAXX** (*Don't Just Watch. Verify. • Facts. Not Hype.*) is a full-stack web application separated into a **FastAPI backend** (`backend/`, ready for **Railway**) and a **static SPA frontend** (`frontend/`, ready for **Vercel**).

## Project Structure
- `backend/` — FastAPI REST API, SQLite database, tiered RAG retrieval, and video/claim verification engine ([Railway](https://railway.app) ready via `Procfile` and `railway.json`).
- `frontend/` — Static HTML/CSS/JS SPA with runtime API URL configuration and SPA routing ([Vercel](https://vercel.com) ready via `vercel.json`).

---

## Run Locally
1. **Start the Backend** (`http://127.0.0.1:8000`):
   ```powershell
   cd backend
   pip install -r requirements.txt
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
2. **Start the Frontend** (`http://127.0.0.1:3000`):
   ```powershell
   cd frontend
   python serve_spa.py
   ```
   Or double-click `start_faxx.bat` from the project root, then open `http://127.0.0.1:3000`.

---

## Deploy Backend to Railway
1. Push this repository to GitHub.
2. In **Railway**, create a **New Project → Deploy from GitHub Repo**.
3. Set **Root Directory** to `backend`.
4. Railway will automatically detect `requirements.txt`, `railway.json`, and `Procfile` (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`).
5. Add **Environment Variables** in Railway:
   - `ADMIN_PASSCODE` — e.g. your admin passcode
   - `CORS_ORIGINS` — `*` (or your Vercel URL, e.g. `https://your-faxx-app.vercel.app`)
   - Optional AI/RAG keys: `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENAI_API_KEY`, `TAVILY_API_KEY`, `GOOGLE_FACT_CHECK_API_KEY`
   - *(Optional for persistent data)* Attach a Railway Volume mounted at `/data` and set `DB_PATH=/data/faxx.db` and `UPLOAD_DIR=/data/uploads`.
6. Copy your live Railway URL (e.g., `https://faxx-backend.up.railway.app`).

---

## Deploy Frontend to Vercel
1. In **Vercel**, import the same GitHub repository.
2. Set **Root Directory** to `frontend`.
3. Add **Environment Variable** in Vercel:
   - `FAXX_API_URL` = `https://your-railway-backend-url.up.railway.app` *(no trailing slash)*
4. Deploy! `frontend/vercel.json` automatically writes `config.js` with `FAXX_API_URL` during build and handles SPA rewrites (`/check/:id`, `/admin`, `/history`).

---

## Run Backend Tests
```powershell
cd backend
python -m unittest discover -s tests
```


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

# Academic Helper — Backend

FastAPI + RAG backend for a Bengali educational Q&A chatbot over Bangladesh NCTB
board textbooks. Answers are grounded strictly in ingested book content, with
citations, math/LaTeX support, per-class scoping, and role-based access.

## Tech stack
- **FastAPI** (async) + **Uvicorn**
- **ChromaDB** — vector store for book chunks
- **PostgreSQL** (SQLAlchemy async + Alembic) — users, chat sessions, feedback
- **Google Gemini** — embeddings + answer generation
- **JWT** auth (bcrypt passwords), SMTP for OTP / teacher invitations

## Prerequisites
- Python 3.12+
- PostgreSQL (running, database created)
- A Google Gemini API key

## Setup
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # then fill in real values
alembic upgrade head               # apply DB migrations
```

## Run
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
- Health: `http://localhost:8000/api/v1/health`
- API docs (Swagger): `http://localhost:8000/docs`

A super-admin is auto-created on first startup from the `SUPER_ADMIN_*` env vars.

## Ingesting books
Books are Markdown files named like `Class6(গণিত).md` (the `class` is parsed from
the prefix). Upload via the admin API (`POST /api/v1/books/upload`) or the bulk
script. Ingestion chunks the text, classifies headings (LLM) for clean section
references, embeds the chunks, and stores them in ChromaDB.

## Key features
- **Class-scoped Q&A** — students are limited to their selected class's books
  (enforced server-side); teachers/admins see all classes with an optional filter.
- **Grounded generation** — answers only from retrieved book context; math
  answers rendered as clean Markdown + LaTeX with a self-verification pass.
- **Roles** — `super_admin` (manage books + invite teachers), `teacher` (view
  books, give feedback), `user`/student (chat within their class).
- **References** — each answer cites book / section (`অনুচ্ছেদ`); page numbers are
  intentionally never fabricated.

## Project layout
```
app/
  api/         # routes: auth, chat, users, admin, books (ingest)
  services/    # retriever, generator, chunker, embedder, verifier, classifier …
  models/      # SQLAlchemy models (User, ChatSession, ChatMessage, Feedback)
  schemas/     # Pydantic request/response schemas
  prompts/     # LLM system prompts
  core/        # config, db, security, class labels
  middleware/  # auth guards
alembic/       # DB migrations
```

## Notes
- `chroma_db/` and `logs/` are generated at runtime and git-ignored.
- Never commit `.env`.

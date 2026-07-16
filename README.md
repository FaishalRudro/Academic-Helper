# 📚 Academic Helper

A Bengali-first AI Q&A platform built over **Bangladesh NCTB board textbooks**.
Students ask questions (in Bangla or English) and get answers grounded
**strictly** in the official textbooks — with citations, math/LaTeX rendering,
and per-class scoping. Teachers and admins get book management, a hybrid exam
builder (AI-generated + manual + OCR questions, with optional time limits),
a full user-management directory, student notebooks, and feedback tools.

---

## Table of contents
- [Features](#-features)
- [Architecture](#%EF%B8%8F-architecture)
- [Repository layout](#-repository-layout)
- [Tech stack](#-tech-stack)
- [Security & safety](#-security--safety)
- [Validation rules](#-validation-rules)
- [Local setup](#-local-setup)
- [Environment variables](#-environment-variables)
- [Sample usage (API)](#-sample-usage-api)
- [Book ingestion](#-book-ingestion)
- [Deployment (production)](#-deployment-production)
- [Scaling notes](#-scaling-notes)
- [Operations](#-operations)
- [Roadmap](#-roadmap-not-yet-built)

---

## ✨ Features

### For students
- **Grounded Q&A (RAG)** — every answer is generated only from retrieved
  textbook chunks. If the books don't contain the answer, the bot says so
  instead of guessing. Each answer cites the source book + section.
- **Bilingual** — ask in Bangla or English; the system translates internally
  and searches both language embeddings so phrasing differences don't cause
  misses.
- **Math rendering** — equations, fractions, geometry proofs rendered with
  KaTeX, with a self-verification pass on generated math.
- **Class-scoped access** — a student picks their class once; every answer,
  book, and exam is server-side restricted to that class. A student can never
  see another class's content, even by guessing a book ID.
- **বই পড়া (Reading mode)** — browse a book's full text by chapter, with a
  sidebar table of contents extracted automatically from the book's own
  সূচিপত্র (never hand-typed).
- **Notebook** — save selected passages or chat answers into a personal
  notebook, organized by subject.
- **Chat history** — resumable sessions, pin important ones.
- **Practice exams** — self-generate a practice test for any book/chapter,
  choosing how many MCQ/written questions and an optional time limit;
  unlimited retakes.
- **"Learn from mistakes"** — after grading, one click opens a fresh chat
  pre-loaded with every question you got wrong (your answer + the correct
  one) and asks the assistant to explain each — closes the loop from
  "tested" back to "taught," grounded in the same book content.
- **"আমার সহায়ক" (My Assistant)** — a personal dashboard of per-chapter
  performance (weak/ok/strong), built from your own exam history, with
  ranked "practice this next" recommendations that jump straight into a
  pre-filled practice-exam form for that exact chapter.

### For teachers
- Everything students get, plus:
- **Hybrid exam builder** — combine three question sources in one exam:
  1. **AI-generated**, from a natural-language instruction (e.g. "10 MCQs on
     photosynthesis, class 8 বিজ্ঞান") — grounded in the actual book content.
  2. **Manual entry** — type your own questions/answers directly.
  3. **OCR from a photo** — snap a picture of a handwritten/printed question,
     the system extracts structured question+answer via Gemini multimodal.
- **Suggested tests** — any exam a teacher/admin creates for a class
  automatically appears as a "suggested test" in exam mode for every student
  in that class — no manual assignment step. Students can only read/attempt
  it **once** (a graded suggested test is locked against retakes — see
  [Security & safety](#-security--safety)); each student's attempt and score
  are tracked separately.
- **Optional time limit** — any exam (self-practice or teacher-built) can
  have a time limit in minutes; the student sees a live countdown and the
  attempt auto-submits (grading whatever was answered) when it hits zero.
- **Feedback** — rate/comment on the bot's answers to flag quality issues.
- View books across all classes (read-only).

### For super admins
- **Book upload & ingestion** — upload a board book as Markdown; the pipeline
  auto-detects chapter structure from the book's own table of contents (see
  [Book ingestion](#-book-ingestion)) — no hardcoded chapter names, no
  per-book configuration.
- **User management** — a searchable, filterable directory of every student,
  teacher, and admin: edit a name/class, activate/deactivate an account
  (blocks login without deleting their history), or permanently delete one.
  Invite new teachers by email (they set their own password via the invite
  link). Super admin accounts are protected from being deactivated, deleted,
  or promoted-into from this screen — see
  [Security & safety](#-security--safety).
- **Full system visibility** — every class/book/exam across the platform.

---

## 🏗️ Architecture

```
┌─────────────┐   HTTPS + httpOnly JWT cookie   ┌─────────────┐
│  Frontend   │ ───────────────────────────────►│  Backend    │
│  Next.js    │◄─────────────────────────────── │  FastAPI    │
└─────────────┘                                  └──────┬──────┘
  deployed separately (e.g. Vercel)                     │
                                    ┌─────────────────────┼─────────────────────┐
                                    ▼                     ▼                     ▼
                              ChromaDB              PostgreSQL              Google Gemini
                          (book chunk vectors,   (users, sessions,        (LLM: translation,
                           local embeddings)       exams, feedback)        classification,
                                    │                                      answer generation,
                                    ▼                                      OCR)
                              Redis (rate limiting,
                               OTP store, semantic
                               response cache)
```

**Request flow for a chat query** (`POST /api/v1/chat`):
1. Detect language (Bangla/English), reject anything else.
2. Translate the query into the other language for **bilingual retrieval**
   (searches both embeddings, since the book text and a student's phrasing
   don't always line up 1:1).
3. Retrieve top-K chunks from ChromaDB, scoped to the student's class and
   (optionally) a specific book.
4. **Verify** — an LLM check confirms the retrieved chunks actually contain
   an answer to the question (including a named-entity check, so a query
   about "Munira" doesn't get a topically-similar-but-wrong chunk approved).
   If verification fails, the bot returns "answer not found" instead of
   generating anything.
5. **Generate** — the primary LLM writes the answer from the verified
   context only, with inline citations. A post-hoc metadata check scrubs any
   page-number citation that doesn't actually match the source chunk.
6. Every query logs a `chat_metrics` line (retrieval max/avg similarity,
   verifier pass/fail, hallucination scrub count) for observability — see
   [Operations](#-operations).

---

## 📁 Repository layout

```
backend/            FastAPI + RAG pipeline + PostgreSQL + ChromaDB
  app/
    api/            Route handlers (auth, chat, ingest, exams, admin, ...)
    services/        RAG pipeline (retriever, verifier, generator), ingestion,
                     TOC/heading extraction, OCR
    models/          SQLAlchemy models
    middleware/      Auth, security headers, rate-limit glue
    core/            Config, DB sessions (async + sync), Redis, rate limiter,
                     durable job queue (RQ)
  alembic/           DB migrations
  scripts/           backup.sh (Postgres + Chroma + uploads), loadtest.py (Locust)
  worker.py          RQ worker process entrypoint (book ingestion)
  Dockerfile
  requirements.txt
  requirements-dev.txt  Dev/test-only deps (Locust) — not installed in prod containers
frontend/           Next.js (Pages Router) + Tailwind + shadcn/ui
  app/api/          Next.js route handlers acting as an auth proxy to the backend
  components/        Views: chat, reading, exams, notebook, assistant,
                     book manager, user management, teacher-invite dialog
  lib/               API clients (lib/api/*), auth context, formatting
                     (Markdown+LaTeX), URL state, class labels
  Dockerfile
docker-compose.yml  Self-hosted stack: postgres + redis + chroma server + backend + worker (+ optional frontend)
Data/               Source textbook Markdown files (input to ingestion), per class
```

---

## 🧰 Tech stack

| Layer | Choice | Why |
|---|---|---|
| Backend framework | FastAPI (async) + Uvicorn/Gunicorn | Async I/O for concurrent LLM/DB calls |
| Vector DB | ChromaDB | Simple, embeddable, supports both local and client/server modes |
| Relational DB | PostgreSQL (SQLAlchemy async + Alembic) | Users, sessions, exams, feedback, book text |
| Embeddings | `BAAI/bge-m3` (local, `sentence-transformers`) | Runs on-device — not subject to a third-party API's rate limits/quota, and free |
| LLM | Google Gemini (`google-genai`) | Translation, classification, verification, generation, OCR |
| Cache / rate limiting | Redis | Distributed rate limiting (survives multi-worker deploy), OTP store, semantic response cache |
| Durable job queue | RQ (Redis Queue) | Book ingestion survives a web-server restart/deploy — runs in a separate `worker.py` process, not FastAPI's in-process `BackgroundTasks` |
| Error tracking | Sentry (optional, `SENTRY_DSN`) | Off by default; captures unhandled exceptions with stack traces, PII stripped |
| Metrics | Prometheus (`GET /metrics`) | Request counts/latencies/status codes per route, via `prometheus-fastapi-instrumentator` |
| Auth | JWT in an **httpOnly cookie** (not localStorage) | Not readable by client JS — mitigates XSS token theft |
| Frontend | Next.js (Pages Router), React, TypeScript | |
| Styling | Tailwind CSS v4 + shadcn/ui + Radix primitives | |
| Math rendering | KaTeX | |

---

## 🔐 Security & safety

This project went through multiple hardening passes. What's actually in place:

- **Auth**: JWT stored in an httpOnly, `SameSite=Lax` cookie — never exposed
  to client-side JavaScript (mitigates token theft via XSS). Passwords are
  hashed with bcrypt (off the event loop via `asyncio.to_thread`, so a login
  storm can't stall other requests).
- **RBAC**: every route is gated by role (`super_admin` / `teacher` / `user`)
  via FastAPI dependencies; ownership checks on top of role checks (e.g. a
  teacher can only edit exams they created).
- **Class isolation is server-side, not client-side**: a student's
  `class_name` comes from their authenticated user record, never from a
  request parameter — so there is no way to view another class's content by
  editing a request.
- **Rate limiting** (`slowapi` + Redis): login/signup, chat, and
  exam-generation endpoints are all rate-limited. Redis-backed, so limits
  hold across multiple backend workers/instances (not per-process in-memory
  counters). Fails open (not closed) if Redis itself is down, so an outage
  degrades to "no rate limiting" rather than a hard 500 on every request.
- **OTP lockout**: OTP codes lock after `OTP_MAX_ATTEMPTS` wrong tries.
- **CORS**: locked to exactly one origin (`FRONTEND_URL`) — not a wildcard.
- **Security headers**: `X-Content-Type-Options`, `X-Frame-Options: DENY`,
  `Referrer-Policy`, `Content-Security-Policy`, and HSTS (production only).
- **Secrets boot guard**: the app **refuses to start in production** if
  `SECRET_KEY`, `SUPER_ADMIN_PASSWORD`, `GEMINI_API_KEY`, `POSTGRES_PASSWORD`,
  or `COOKIE_SECURE` are still at their insecure placeholder/default values.
- **No stack-trace leaks**: a global exception handler logs the full
  traceback server-side and returns a generic `Internal server error` to the
  client — internals are never echoed back in a response.
- **API docs disabled in production**: `/docs`, `/redoc`, `/openapi.json`
  only exist when `ENVIRONMENT != production` — the full route/schema surface
  isn't publicly browsable in prod.
- **File upload limits**: book uploads (`.md` only) are capped at 400 MB;
  exam OCR image uploads are capped and type-checked before processing.
- **Ingestion is all-or-nothing**: if a book upload's background ingestion
  fails partway (network error, embedding failure, etc.), the system
  automatically rolls back — deleting any partial vectors and the orphaned
  database row — so a book is either **fully** ingested or **not present at
  all**, never a half-broken "ghost" entry.
- **LLM output is never trusted blindly**: every LLM-assisted step (heading
  classification, TOC repair, question generation) validates its output
  against a whitelist derived from the actual input document — the model
  can't introduce a chapter, heading, or fact that isn't traceable to the
  source text.
- **Async correctness**: every blocking call in a request path (bcrypt,
  PIL/image processing, the sync Gemini client's retry sleeps, sync ChromaDB
  calls) is offloaded via `asyncio.to_thread` so one slow operation can't
  freeze the event loop for every other concurrent user.
- **Admin-account protection**: a super admin can never be deactivated,
  deleted, or have their role changed via the `/admin/users/*` endpoints
  (checked server-side, not just hidden in the UI) — and no role can be
  *promoted to* super admin from that screen at all, closing off a
  privilege-escalation path.
- **Exam retake integrity**: a teacher/admin-authored ("suggested") exam can
  only be graded once per student — enforced by an atomic DB-level claim
  (`in_progress` → `grading` → `graded`), not just a client-side check, so
  two rapid submits (e.g. a double-tap) can't both grade and double-count a
  score. Answer keys stay hidden until grading completes, so there is no
  window where a student could see the correct answers and resubmit.
- **Concurrency-safe exam attempts**: starting the same exam twice at once
  (e.g. two browser tabs) can't create two attempt rows — a partial unique
  DB index rejects the race, and the loser transparently resumes the
  winner's attempt instead of erroring.

### Known limitations (be aware of these before you scale up)
- Rate limiting depends on Redis being reachable; if you run Redis as a
  single instance with no HA, a Redis outage removes rate limiting (fails
  open) — acceptable for a small deployment, not for a high-traffic one.
- Local ChromaDB mode (`CHROMA_HOST` unset) supports exactly one backend
  worker — see [Scaling notes](#-scaling-notes).

---

## ✅ Validation rules

Exact patterns enforced server-side (Pydantic validators in
`backend/app/schemas/user.py`) — client-side forms mirror these but the
server is the source of truth; a request that skips the UI still can't get
an invalid value past the API.

**Password** — checked as four separate rules (equivalent to the single
regex below), each with its own error message so a rejected password says
exactly what's missing rather than a generic "invalid":
```
^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[@$!%*?&#_]).{8,}$
```
| Rule | Requirement |
|---|---|
| Length | at least 8 characters |
| Uppercase | at least one `A`–`Z` |
| Lowercase | at least one `a`–`z` |
| Digit | at least one `0`–`9` |
| Special character | at least one of `` @ $ ! % * ? & # _ `` |

**Email** — validated via Pydantic's `EmailStr` on the backend (RFC-5322-ish,
requires a real `local@domain.tld` shape) on every endpoint that accepts an
email (signup, login, invite, password reset). The teacher-invite dialog's
frontend field additionally pre-checks with:
```
^[^\s@]+@[^\s@]+\.[^\s@]+$
```
— a fast client-side sanity check only; the backend's `EmailStr` check is
what actually gates account creation.

**OTP code** — exactly 6 digits, single-use, expires after
`OTP_EXPIRE_SECONDS` (default 300s), and locks after `OTP_MAX_ATTEMPTS`
(default 5) wrong tries — see [Security & safety](#-security--safety).

**Class name** (`class_name`) — not a free-text field anywhere a student can
reach; always chosen from the live list returned by `GET /api/v1/classes`
(the classes that actually have ingested books), so a student can never set
their scope to a class that doesn't exist or has no content.

---

---

## 🚀 Local setup

Run backend and frontend in separate terminals. Requires Python 3.12+,
Node 20+, PostgreSQL, and Redis running locally (or point at remote
instances via env vars).

**1) Backend**
```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env          # fill in GEMINI_API_KEY, DB creds, SECRET_KEY, ...
alembic upgrade head          # apply DB migrations

uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
- Health check: `http://localhost:8000/api/v1/health`
- Swagger docs (dev only): `http://localhost:8000/docs`

A super-admin account is auto-created on first startup from `SUPER_ADMIN_*`.

**2) Frontend**
```bash
cd frontend
npm install
cp .env.example .env          # BACKEND_API_BASE_URL=http://localhost:8000/api/v1
npm run dev                   # → http://localhost:3000
```

Open **http://localhost:3000** and log in with the super-admin credentials
from your backend `.env`.

---

## 🔧 Environment variables

Full, commented lists live in `backend/.env.example` and
`frontend/.env.example` — copy them to `.env` and fill real values. **Never
commit a real `.env`.** Highlights:

**Backend** (`backend/.env`)
| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Google Gemini key — LLM calls only (embeddings are local) |
| `SECRET_KEY` | JWT signing secret — must be a long random value in production |
| `COOKIE_SECURE` | Must be `true` in production (HTTPS); boot refuses to start otherwise |
| `ENVIRONMENT` | `development` \| `production` — gates docs exposure, HSTS header, secret checks |
| `FRONTEND_URL` | The frontend's **public URL** — required for CORS + email links. Since frontend and backend deploy separately, set this to your actual deployed frontend domain (e.g. `https://app.yourschool.com`), not `localhost` |
| `POSTGRES_*` | Postgres connection |
| `REDIS_URL` | Redis connection (rate limiting, OTP, semantic cache, and the RQ durable job queue used for book ingestion) |
| `CHROMA_HOST` / `CHROMA_PORT` | Leave `CHROMA_HOST` empty for local-disk mode (1 worker only); set it to run against a Chroma server (multi-worker safe) |
| `SUPER_ADMIN_*` | First-run admin account bootstrap |
| `SMTP_*` | Outbound email for OTP / teacher invitations |
| `SENTRY_DSN` | Optional — error tracking. Empty (default) disables it entirely |

**Frontend** (`frontend/.env`)
| Variable | Purpose |
|---|---|
| `BACKEND_API_BASE_URL` | The backend's **public API URL**, e.g. `https://api.yourschool.com/api/v1`. The frontend's Next.js API routes proxy to this server-side — the browser never talks to the backend directly, and the JWT cookie is only ever set/read by this proxy |

> **Deploying frontend and backend separately** (e.g. frontend on Vercel,
> backend on a VM/container host): point the frontend's
> `BACKEND_API_BASE_URL` at the backend's public URL, and the backend's
> `FRONTEND_URL` at the frontend's public URL. Both must be the real HTTPS
> domains — CORS and cookie scoping depend on getting this pair right in
> both directions.

---

## 🧪 Sample usage (API)

All authenticated requests need the JWT cookie set by `/api/v1/auth/login`
(the frontend's proxy route handles this automatically; shown here as raw
HTTP for clarity).

**Login**
```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "admin@example.com", "password": "ChangeThisAdminPassword123!"}' \
  -c cookies.txt
```
```json
{
  "detail": "Login successful.",
  "user": { "id": 1, "name": "Super Admin", "email": "admin@example.com", "role": "super_admin" }
}
```

The examples below are not made up — they're taken directly from the actual
board books shipped in `Data/Bangla Version/`, so you can verify them against
the source `.md` files yourself.

**Ask a factual question** (student, class already scoped server-side)
```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -b cookies.txt \
  -d '{"query": "সালোকসংশ্লেষণ কাকে বলে?", "top_k": 5}'
```
```json
{
  "llm_answer": "যে জৈব-রাসায়নিক প্রক্রিয়ায় উদ্ভিদের সবুজ অংশ সূর্যালোকের উপস্থিতিতে পানি ও কার্বন ডাইঅক্সাইড কাজে লাগিয়ে শর্করা জাতীয় খাদ্য উৎপাদন করে, তাকে সালোকসংশ্লেষণ বলে। উদ্ভিদের পাতার সবুজ প্লাস্টিড সালোকসংশ্লেষণে অংশ নেয়; এই প্লাস্টিডের ভিতরে সৌরশক্তি, পানি এবং কার্বন ডাইঅক্সাইড বিক্রিয়া করে অক্সিজেন ও গ্লুকোজ উৎপন্ন করে। [সালোকসংশ্লেষণ অধ্যায়, বিজ্ঞান — ৬ষ্ঠ শ্রেণি, পৃষ্ঠা ৩৮]",
  "query_lang": "bn",
  "is_question_text_present": true,
  "retrieved_chunks": [ { "book_name": "বিজ্ঞান", "section": "সালোকসংশ্লেষণ", "score": 0.83 } ],
  "session_id": 14,
  "message_id": 87
}
```
(Source: `Data/Bangla Version/Class 6/Class6(বিজ্ঞান).md`, সালোকসংশ্লেষণ chapter.)

If the books don't contain the answer:
```json
{ "llm_answer": "দুঃখিত, আপনার প্রশ্নের উত্তর প্রদত্ত কিতাবসমূহে পাওয়া যায়নি।", "retrieved_chunks": [] }
```

**Ask a tough math question** — this is an actual worked example from the
Class 9-10 গণিত (দ্বিঘাত সমীকরণ) chapter, the kind of multi-step algebra
problem the answer-verification pass exists for:
```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -b cookies.txt \
  -d '{"query": "সমাধান করো: ((x+a)/(x-a))^2 - 5((x+a)/(x-a)) + 6 = 0", "top_k": 5}'
```
```json
{
  "llm_answer": "ধরি, $\\frac{x+a}{x-a} = y$\n\nতাহলে সমীকরণটি হয়: $y^2 - 5y + 6 = 0$\n\n$\\Rightarrow y^2 - 2y - 3y + 6 = 0$\n$\\Rightarrow y(y-2) - 3(y-2) = 0$\n$\\Rightarrow (y-2)(y-3) = 0$\n\n$\\therefore y = 2$ অথবা $y = 3$\n\n**যখন $y = 2$:** $\\frac{x+a}{x-a} = 2 \\Rightarrow x+a = 2x-2a \\Rightarrow x = 3a$\n\n**যখন $y = 3$:** $\\frac{x+a}{x-a} = 3 \\Rightarrow x+a = 3x-3a \\Rightarrow x = 2a$\n\n$\\therefore$ সমাধান: $x = 3a$ অথবা $x = 2a$ [উদাহরণ ১১, দ্বিঘাত সমীকরণ, গণিত — ৯ম-১০ম শ্রেণি]",
  "query_lang": "bn",
  "is_question_text_present": true
}
```
(Source: `Data/Bangla Version/Class 9-10/Class9-10(গণিত).md`, উদাহরণ ১১ — the
substitution trick `y = (x+a)/(x-a)` reduces it to an ordinary quadratic
before solving back for `x`.)

> The `llm_answer` field above is raw text with LaTeX delimiters (`$...$`) —
> a JSON code block can't render that, so it looks like escaped text here.
> The frontend renders it as proper math via KaTeX. Unpacked, the answer
> reads:
>
> Let (x+a)/(x-a) = y. The equation becomes y² − 5y + 6 = 0, which factors
> as (y−2)(y−3) = 0, so y = 2 or y = 3. Substituting back: when y = 2,
> x = 3a; when y = 3, x = 2a. **Solution: x = 3a or x = 2a.**

**Upload a book** (super admin)
```bash
curl -X POST http://localhost:8000/api/v1/books/upload \
  -b cookies.txt \
  -F "file=@Class6(বিজ্ঞান).md" \
  -F "book_name=বিজ্ঞান" \
  -F "class_name=Class6" \
  -F "year=2025"
```
```json
{ "status": "started", "message": "Ingestion process started in background for book: বিজ্ঞান." }
```

**AI-generate exam questions for a class** (teacher/super admin) — generated
questions are grounded in the actual chapter text, in the same style as the
book's own নমুনা প্রশ্ন (sample questions) section:
```bash
curl -X POST http://localhost:8000/api/v1/exams/generate \
  -b cookies.txt -H "Content-Type: application/json" \
  -d '{"book_id": "book_a1b2c3d4", "chapter": "বাস্তব সংখ্যা", "num_mcq": 2, "num_written": 0}'
```
```json
{
  "exam_id": 42,
  "title": "বাস্তব সংখ্যা",
  "total_marks": 2,
  "num_questions": 2
}
```
`GET /api/v1/exams/42` then returns the generated questions — compare with
the book's own নমুনা প্রশ্ন in `Class9-10(গণিত).md` (অধ্যায় ১):
```json
{
  "questions": [
    {
      "type": "mcq",
      "prompt": "তিনটি ক্রমিক স্বাভাবিক সংখ্যার গুণফল সর্বদাই নিচের কোন সংখ্যা দ্বারা বিভাজ্য হবে?",
      "options": ["৫", "৬", "৭", "১১"],
      "marks": 1
    },
    {
      "type": "mcq",
      "prompt": "যেকোনো তিনটি ক্রমিক পূর্ণসংখ্যার যোগফল সর্বদা নিচের কোন সংখ্যা দ্বারা বিভাজ্য হবে?",
      "options": ["২", "৩", "৪", "৫"],
      "marks": 1
    }
  ]
}
```
(Questions containing math expressions are stored with LaTeX delimiters,
e.g. `"a^2 + 1"` — the frontend renders these as proper equations via
KaTeX; a raw JSON code block like the one above can't render LaTeX, so
this example uses a plain-text question instead.)

**Suggested tests for students** — any exam a teacher/super-admin generates
or hand-builds for a class (`class_name` set on the exam) automatically
shows up for every student in that class as a "suggested test" in exam
mode — no separate assignment step needed:
```bash
curl -X GET http://localhost:8000/api/v1/exams/suggested -b student_cookies.txt
```
```json
{
  "exams": [
    { "exam_id": 42, "title": "বাস্তব সংখ্যা", "subject": "গণিত", "class_name": "Class9-10",
      "total_marks": 2, "format": "mcq", "already_attempted": false }
  ]
}
```

**User management** (super admin) — search/filter every account, then edit
or deactivate one:
```bash
curl -G http://localhost:8000/api/v1/admin/users \
  -b cookies.txt --data-urlencode "q=rahim" --data-urlencode "role=user"
```
```json
{
  "total": 1, "page": 1, "size": 10,
  "users": [
    { "id": 14, "name": "Abdur Rahim", "email": "rahim@example.com",
      "role": "user", "is_active": true, "is_verified": true, "class_name": "Class8" }
  ]
}
```
```bash
# Correct a student's class
curl -X PATCH http://localhost:8000/api/v1/admin/users/14/profile \
  -b cookies.txt -H "Content-Type: application/json" \
  -d '{"class_name": "Class9-10"}'

# Deactivate an account (blocks login, keeps their history — chats, exam
# attempts, notes are NOT deleted)
curl -X PATCH http://localhost:8000/api/v1/admin/users/14/status \
  -b cookies.txt -H "Content-Type: application/json" -d '{"is_active": false}'
```
Attempting any of these on a super-admin account, or trying to set
`"role": "super_admin"` via the role-change endpoint, is rejected with `400`
— see [Security & safety](#-security--safety).

---

## 📖 Book ingestion

Books are uploaded as UTF-8 Markdown (converted from the original PDF).
Ingestion is fully generic — **no hardcoded chapter names, keyword lists, or
per-book configuration of any kind**:

1. **TOC repair** — some PDF→Markdown conversions drop or split a chapter's
   heading while its body text survives. The pipeline cross-checks the
   book's own সূচিপত্র/Contents table against the `#` headings actually
   present in the body, and repairs mismatches via (a) merging a
   split heading, (b) promoting a surviving-but-unmarked heading line, or
   (c) as a last resort, asking an LLM to locate a vanished chapter's start
   by topic shift — verified against a verbatim snippet from the source
   text so it can't hallucinate a location.
2. **Chapter list extraction** — read directly from the book's own TOC
   table. Column selection (which column holds titles vs. a serial number)
   is data-driven: whichever column's values actually match real body
   headings wins, regardless of whether the numbering is digits, Bangla
   numerals, or ordinal words, and regardless of language. No fixed column
   position and no word list of any kind.
3. **Chunking** — text is split into overlapping word-window chunks, each
   tagged with its resolved chapter (fuzzy-matched against TOC spelling
   variants) for citation.
4. **Embedding** — local `BAAI/bge-m3` model (both Bangla and English
   representations), stored in ChromaDB.
5. **Rollback on failure** — if any step fails (network error, embedding
   error, etc.), the book is fully rolled back: no orphaned database row, no
   partial vectors. See [Security & safety](#-security--safety).

---

## 🚢 Deployment (production)

**Frontend and backend are deployed as two independent services** — they do
not need to share a host. A common split: frontend on Vercel (or any Node
host), backend on a VM/container platform with Postgres + Redis + Chroma.

### Backend
```bash
cd backend
docker build -t board-books-backend .
docker run -d --name backend \
  --env-file .env \
  -p 8000:8000 \
  board-books-backend
```
Or use the provided `docker-compose.yml` at the repo root, which wires up
Postgres, Redis, a Chroma server, the backend, and an ingestion **worker**
process together:
```bash
docker compose up -d postgres redis chroma backend worker
```
This runs `alembic upgrade head` automatically on container start, then
serves via **Gunicorn + Uvicorn workers** (not the `--reload` dev server).
The `worker` service runs `python worker.py` — a separate RQ worker process
that picks up book-ingestion jobs from Redis (see
[Scaling notes](#-scaling-notes)). Scale it independently of the web
process with `docker compose up -d --scale worker=3` if you need to ingest
several books concurrently.

Before going live, in `backend/.env`:
- [ ] `ENVIRONMENT=production`
- [ ] `SECRET_KEY` — long random value (not the placeholder)
- [ ] `SUPER_ADMIN_PASSWORD` — changed from the placeholder, then rotate again after first login
- [ ] `COOKIE_SECURE=true` (requires HTTPS in front of the backend)
- [ ] `GEMINI_API_KEY` — a real key with billing enabled (the free tier's
      20 requests/day quota is not viable for real traffic)
- [ ] `FRONTEND_URL` — the frontend's real HTTPS domain
- [ ] `POSTGRES_PASSWORD` — changed from the placeholder
- [ ] `CHROMA_HOST` — set if running more than one backend worker (see
      [Scaling notes](#-scaling-notes))
- [ ] A reverse proxy (nginx/Caddy) terminating TLS in front of the backend
- [ ] A scheduled cron job running `backend/scripts/backup.sh` (see
      [Operations](#-operations)) — the script exists, but scheduling it
      (cron/systemd timer) is an infra step outside this repo
- [ ] `SENTRY_DSN` — optional, but recommended in production for error
      visibility (see [Operations](#-operations))

The app **refuses to boot** in production if any secret is still at its
insecure default — this is enforced in code, not just documented here.

### Frontend
```bash
cd frontend
docker build --build-arg BACKEND_API_BASE_URL=https://api.yourschool.com/api/v1 \
  -t board-books-frontend .
docker run -d --name frontend \
  -e BACKEND_API_BASE_URL=https://api.yourschool.com/api/v1 \
  -p 3000:3000 \
  board-books-frontend
```
Or deploy directly to Vercel/Netlify — it's a standard Next.js app; just set
`BACKEND_API_BASE_URL` in the platform's environment settings.

---

## 📈 Scaling notes

- **ChromaDB**: by default the backend writes to a local SQLite-backed
  directory (`CHROMA_DB_PATH`). This is only safe with **exactly one**
  backend worker/instance — concurrent writers to the same local Chroma
  directory risk corruption. To run more than one worker (`WEB_CONCURRENCY`
  > 1) or more than one backend replica, set `CHROMA_HOST`/`CHROMA_PORT` to
  point at a **Chroma server** instead (the `chroma` service in
  `docker-compose.yml` does this) — every worker then talks to the same
  server process, which serializes access correctly.
- **Rate limiting** is Redis-backed, so it already works correctly across
  multiple backend workers/instances as long as they share one Redis.
- **Database connection pool**: `backend/app/core/postgres.py` sets
  `pool_size=5, max_overflow=10` per worker process — if you run N workers,
  total possible connections is roughly `N × 15`; check this against your
  Postgres provider's connection limit before scaling workers up.
- **Ingestion** runs as a job on a durable Redis-backed queue (RQ — see
  `app/core/queue.py`) processed by a separate `worker.py` process, not
  FastAPI's in-process `BackgroundTasks` — a web server restart/deploy
  mid-ingestion no longer loses the job. Run more than one `worker.py`
  process (or `docker compose up --scale worker=3`) to ingest multiple
  books in parallel; RQ load-balances jobs across whichever workers are up.

---

## 🛠️ Operations

- **Logs**: rotating file logs in `LOG_DIR` (default `./logs/app.log`, 10 MB
  × 5 backups) plus stdout — both are wired to the same handlers, so
  container log collection (stdout) and the on-disk file stay in sync.
- **Chat quality metrics**: every `/api/v1/chat` call logs one line:
  ```
  chat_metrics | user=<id> | query='...' | chunks=<n> | retrieval_max=<score> |
  retrieval_avg=<score> | verifier_passed=<bool> | hallucinated_pages_scrubbed=<n>
  ```
  Grep this to monitor retrieval relevancy and hallucination-scrub rate
  without a separate dashboard.
- **Health checks**: `GET /api/v1/health` (liveness), `GET
  /api/v1/health/ready` (deep check — Postgres + Redis reachability).
- **Metrics**: `GET /metrics` (Prometheus text format — request counts,
  latency histograms, and status codes per route, via
  `prometheus-fastapi-instrumentator`). Not auth-gated — restrict access at
  the network level (firewall/reverse-proxy rule) in production; don't
  expose it on the open internet. Point a Prometheus server's scrape config
  at it, or `curl localhost:8000/metrics` directly.
- **Error tracking**: set `SENTRY_DSN` in `.env` (see `.env.example`) to
  report unhandled exceptions to Sentry with stack traces — off by default
  (empty DSN = no-op, zero overhead). `send_default_pii=False` is hardcoded
  so request bodies/cookies/user IPs (which can include student answers)
  are never attached to error reports.
- **Backups**: `backend/scripts/backup.sh` dumps Postgres (`pg_dump`,
  gzipped) and archives the Chroma vector store + uploaded student-answer
  images into one timestamped directory, with automatic pruning of backups
  older than `RETENTION_DAYS` (default 14 days). Run it directly for a
  local/dev setup, or with `COMPOSE=1 ./scripts/backup.sh` to back up a
  running docker-compose deployment. Restore commands are printed at the
  end of every run. Put it on a cron schedule matching how much data loss
  you can tolerate (nightly = up to 24h RPO in the worst case) — and
  periodically test an actual restore rather than assuming a backup file is
  valid.
- **Load testing**: `backend/scripts/loadtest.py` is a Locust script
  exercising `/api/v1/health`, `/api/v1/auth/login`, and `/api/v1/subjects`
  (optionally `/api/v1/chat` too, see the file's docstring — off by default
  since it calls a real LLM and costs real API quota). Run:
  ```bash
  .venv/bin/locust -f scripts/loadtest.py --host http://localhost:8000 \
    --users 20 --spawn-rate 5 --run-time 60s --headless
  ```
  A real run against a single-worker dev server (20 concurrent users, 60s,
  570 total requests) measured: `/api/v1/health` p50 2ms / p99 65ms,
  `/api/v1/subjects` p50 3ms / p99 180ms, `/api/v1/auth/login` p50 180ms /
  p99 240ms (bcrypt hashing dominates login latency by design), 0 failures.
  These numbers are from one dev machine with `WEB_CONCURRENCY=1` — re-run
  it against your actual deployment (multi-worker, real hardware) before
  trusting it for capacity planning.

---

## 🗺️ Roadmap (not yet built)
Ideas discussed but not implemented — not commitments, just a running list:
hybrid BM25 + vector retrieval (to catch named-entity retrieval misses that
pure embedding similarity sometimes does), spaced-repetition flashcards,
offline/PWA mode, bulk student CSV import (bulk-invite is currently
one-at-a-time, same as teachers), class-wide analytics, negative marking,
question-bank reuse across exams, multi-tenancy, and infra/hosting-level
hardening that needs actual separate infrastructure to be worth doing
(Grafana dashboards, OpenTelemetry collector, true Postgres/Redis/Chroma
high-availability with replication and failover).

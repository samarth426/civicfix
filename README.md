# CivicFix

CivicFix turns a community issue into a structured, actionable report. Residents submit a
photo, location, and description of a problem; the platform analyzes the report with AI to
identify the issue category, estimate severity, and recommend the right city department.
Duplicate reports are detected automatically, and residents can track progress from
**Submitted** through **Under Review**, **In Progress**, and **Resolved**.

Administrators get a separate dashboard (not linked from the public site) where they can
review reports, filter and search issues, assign departments, update statuses, add public
or internal notes, confirm duplicates, and monitor reporting trends.

## Features

- **Resident portal** — photo upload, address and/or GPS coordinates, description
- **AI triage** — category, severity score (0–10), department routing, recommended action,
  and a one-sentence summary for every report
- **Provider fallback** — Groq → Gemini → OpenRouter → deterministic rule-based heuristics;
  the app stops at the first provider that answers and remembers the healthy one
- **Duplicate detection** — text similarity + geo-proximity over recent open reports,
  auto-flagged above a 72% match for admin confirmation
- **Tracking codes** — every report gets an ID like `CF-A1B2C3` with a public status timeline
- **Admin dashboard** — stats (open/critical/resolved/avg resolution time), search,
  status/category/severity filters, pagination, category breakdown, 14-day activity chart
- **Honest AI labeling** — results are always labeled with the provider used; heuristic-only
  results are explicitly marked "Auto-analysis", never as AI-generated

## Tech stack

- Python 3.12+ / FastAPI / Jinja2 templates
- SQLite (no external database needed)
- Vanilla HTML/CSS/JS frontend (no build step, no CDN dependencies)

## Setup

```bash
cd civicfix
python -m venv .venv
# Windows:
.venv\Scripts\python -m pip install -r requirements.txt
# macOS/Linux:
.venv/bin/python -m pip install -r requirements.txt
```

### Environment variables

Copy `.env.example` to `.env` and fill in what you have. All keys are optional — without
any of them CivicFix falls back to built-in rule-based triage.

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Groq API key (free tier available) — primary provider |
| `GROQ_MODEL` | Optional; comma-separated fallback models |
| `GEMINI_API_KEY` | Google AI Studio key (free tier) — second provider |
| `GEMINI_MODEL` | Optional; comma-separated fallback models |
| `OPENROUTER_API_KEY` | OpenRouter key (`:free` models) — third provider |
| `OPENROUTER_MODEL` | Optional; comma-separated fallback models |
| `OPENAI_API_KEY` | OpenAI key (paid) — optional extra provider |
| `ADMIN_PASSWORD` | Admin dashboard password |

`.env` is gitignored and never leaves the backend: all AI calls are made server-side from
FastAPI, and no key is ever sent to the browser.

## Run

```bash
# Windows:
.venv\Scripts\python -m uvicorn app.main:app --port 8000
# macOS/Linux:
.venv/bin/python -m uvicorn app.main:app --port 8000
```

- Resident portal: http://127.0.0.1:8000
- Track a report: http://127.0.0.1:8000/track
- Admin dashboard: http://127.0.0.1:8000/admin (password from `ADMIN_PASSWORD`)

The SQLite database (`civicfix.db`) and uploaded photos (`uploads/`) are created
automatically on first run. Delete both for a factory reset.

## Architecture notes

- **User/admin separation:** the public UI contains no admin links. All `/admin*` routes are
  guarded server-side by a session cookie issued only after a password check; unauthenticated
  requests are redirected to `/admin/login`.
- **AI fallback chain:** each request tries Groq first, then Gemini, then OpenRouter
  (OpenAI if configured), stopping at the first success. Timeouts, rate limits, auth errors,
  network failures, and malformed responses all trigger failover. If everything fails, a
  deterministic keyword/severity engine produces the same normalized structure.
- **Normalized analysis result:** every path returns
  `category`, `severity`, `severity_score`, `department`, `summary`, `recommended_action`,
  `confidence`, `provider`, `fallback_used`.

## Demo

1. Submit a report at `/` (e.g., "Deep dangerous pothole near the school") — watch the
   loading state, then the AI triage card with category/severity/department.
2. Copy the tracking code, open `/track?code=...`, see the timeline.
3. Sign in at `/admin`, review the report, change its status, add a note — refresh the
   tracking page to see updates appear publicly.

<img width="1913" height="889" alt="{7FC05112-7564-4BFA-9FA3-28F0F6962DA3}" src="https://github.com/user-attachments/assets/2f4c3d62-800b-403f-b4d3-bfb57a2627a2" />


## Project structure

```
civicfix/
├── app/
│   ├── main.py        # FastAPI routes (public API + admin pages)
│   ├── analyzer.py    # heuristic engine + LLM provider chain
│   ├── duplicates.py  # similar-report detection
│   ├── auth.py        # admin sessions
│   └── db.py          # SQLite schema + helpers
├── templates/         # Jinja2 pages (public + admin/)
├── static/            # CSS + JS
├── requirements.txt
└── .env.example
```

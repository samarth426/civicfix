# CivicFix
<img width="1899" height="895" alt="{A9EB1A1E-52CD-4414-BFB1-332128F1FBAE}" src="https://github.com/user-attachments/assets/38fd833f-6fdc-44ad-9ac9-703d6d850712" />

> **Turn community problems into actionable reports.**

CivicFix is an AI-powered civic reporting platform that helps residents report problems in their communities and helps administrators organize, prioritize, and resolve them.

A resident can submit a **photo, location, and description** of an issue such as a pothole, broken streetlight, damaged sidewalk, or overflowing trash. CivicFix analyzes the report, determines the likely issue category and severity, recommends the appropriate city department, detects potential duplicate reports, and provides a tracking code so the resident can follow its progress.

## Why CivicFix?

Traditional civic reporting can be fragmented and difficult to track. A simple report may need to be manually categorized, prioritized, routed to the correct department, and checked against existing reports.

CivicFix brings those steps into one workflow:

```text
Resident
   ↓
Submit photo + location + description
   ↓
AI Analysis
   ↓
Category + Severity + Department + Recommended Action
   ↓
Duplicate Detection
   ↓
Tracking Code
   ↓
Administrator Review
   ↓
Status Updates
   ↓
Resolved
```

## Key Features

### AI-Powered Triage

Every report can be analyzed for:

* Issue category
* Severity level
* Severity score from 0–10
* Recommended city department
* Recommended action
* Short report summary
* Confidence score

### Multi-Provider AI Reliability

CivicFix is designed so a single unavailable AI service does not bring down the application.

```text
Groq
  ↓ failure
Gemini
  ↓ failure
OpenRouter
  ↓ failure
Rule-Based Heuristics
```

The application stops when a provider successfully returns a valid result.

If every AI provider is unavailable, CivicFix falls back to a deterministic rule-based analysis system.

Heuristic results are explicitly labeled **Auto-analysis** rather than being presented as AI-generated.

### Duplicate Report Detection

CivicFix compares new reports against recent open reports using:

* Text similarity
* Geographic proximity

Potential duplicates above the configured similarity threshold are flagged for administrator review instead of being automatically merged.

### Report Tracking

Every submitted report receives a unique tracking code such as:

`CF-A1B2C3`

Residents can use the code to follow a report through:

**Submitted → Under Review → In Progress → Resolved**

### Administrator Dashboard

Administrators have a separate dashboard for managing reports.

Features include:

* Report search
* Status filters
* Category filters
* Severity filters
* Pagination
* Department assignment
* Status updates
* Public notes
* Internal notes
* Duplicate confirmation
* Open/critical/resolved statistics
* Average resolution time
* Category breakdown
* 14-day reporting activity

The public resident interface does not contain an administrator link.
<img width="1883" height="1080" alt="{DABD2968-671F-4368-BEA0-1A593955E7D5}" src="https://github.com/user-attachments/assets/fc3695d5-6c1e-49c2-8fd4-8c834800d54c" />

## Security

CivicFix keeps AI credentials on the server.

* API keys are stored in environment variables.
* `.env` is excluded from Git.
* API keys are never sent to the browser.
* AI requests are made server-side through FastAPI.
* Administrator routes are protected by server-side authentication.
* Unauthenticated users cannot access administrator functionality simply by navigating to an admin URL.
* AI provider failures are handled without exposing raw server errors to users.

**Never commit your `.env` file or API keys to GitHub.**

## Demo

### 1. Submit a Report

Enter a description and optionally provide a photo and location.

Example:

> Deep dangerous pothole near the school entrance.

CivicFix analyzes the report and produces a structured result.

### 2. Review the AI Analysis

The system identifies information such as:

* **Category:** Pothole
* **Severity:** High
* **Department:** Public Works
* **Recommended action:** Inspect and repair the road hazard

The interface also identifies which analysis provider produced the result.

### 3. Track the Report

Use the generated tracking code to view the report's status timeline.

### 4. Manage the Report

Administrators can review the report, update its status, assign a department, add notes, and confirm potential duplicates.

## Technology

| Layer          | Technology                        |
| -------------- | --------------------------------- |
| Backend        | Python 3.12+, FastAPI             |
| Templates      | Jinja2                            |
| Database       | SQLite                            |
| Frontend       | HTML, CSS, JavaScript             |
| AI Providers   | Groq, Gemini, OpenRouter          |
| Fallback       | Deterministic rule-based analysis |
| Authentication | Server-side admin sessions        |

No external database or frontend build system is required.

## Architecture

```text
                         CivicFix
                            │
                    ┌───────┴───────┐
                    │               │
                Resident         Admin
                  Portal        Dashboard
                    │               │
                    └───────┬───────┘
                            │
                         FastAPI
                            │
              ┌─────────────┼─────────────┐
              │             │             │
          AI Analysis   Duplicate       SQLite
              │         Detection       Database
              │
       ┌──────┼──────┐
       ↓      ↓      ↓
     Groq   Gemini OpenRouter
       │      │      │
       └──────┼──────┘
              ↓
       Rule-Based Fallback
```

All AI providers return a normalized analysis structure:

```text
category
severity
severity_score
department
summary
recommended_action
confidence
provider
fallback_used
```

This keeps the frontend independent of the specific AI provider being used.

## Project Structure

```text
civicfix/
├── app/
│   ├── main.py          # FastAPI routes and application
│   ├── analyzer.py      # AI providers and heuristic fallback
│   ├── duplicates.py    # Duplicate report detection
│   ├── auth.py          # Administrator authentication
│   └── db.py            # SQLite database operations
│
├── templates/
│   └── admin/           # Administrator dashboard templates
│
├── static/              # CSS and JavaScript
├── requirements.txt
├── .env.example
├── .gitignore
└── LICENSE
```

## Local Setup

### 1. Clone the repository

```bash
git clone https://github.com/samarth426/civicfix.git
cd civicfix
```

### 2. Create a virtual environment

Windows:

```bash
python -m venv .venv
.venv\Scripts\activate
```

macOS/Linux:

```bash
python -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Configure environment variables

Copy:

```text
.env.example
```

to:

```text
.env
```

Then add the API credentials you want to use.

All AI keys are optional. If no provider is configured, CivicFix uses its built-in rule-based analysis.

### 5. Start CivicFix

```bash
python -m uvicorn app.main:app --port 8000
```

Open:

```text
http://127.0.0.1:8000
```

## Environment Variables

| Variable             | Purpose                                 |
| -------------------- | --------------------------------------- |
| `GROQ_API_KEY`       | Groq API key                            |
| `GROQ_MODEL`         | Optional Groq model configuration       |
| `GEMINI_API_KEY`     | Google AI Studio API key                |
| `GEMINI_MODEL`       | Optional Gemini model configuration     |
| `OPENROUTER_API_KEY` | OpenRouter API key                      |
| `OPENROUTER_MODEL`   | Optional OpenRouter model configuration |
| `ADMIN_PASSWORD`     | Administrator authentication password   |

Never commit actual secret values.

## Hackathon Demo

A recommended demonstration flow:

1. Open the CivicFix resident portal.
2. Submit a realistic community issue.
3. Show the AI analysis.
4. Point out the category, severity, department, and recommended action.
5. Show the generated tracking code.
6. Open the tracking page.
7. Open the administrator dashboard separately.
8. Update the report status.
9. Return to the tracking page and show the updated status.
10. Demonstrate the AI fallback if appropriate.

## Future Improvements

Potential future development includes:

* Integration with real municipal service systems
* Push/email notifications for residents
* More advanced computer-vision analysis
* Interactive geographic issue maps
* Department-specific workflows
* Public community issue heatmaps
* More sophisticated duplicate clustering
* Analytics for identifying recurring infrastructure problems

## License

CivicFix is released under the **MIT License**.

See [`LICENSE`](LICENSE) for the full license text.

## Author

Built as a civic-tech hackathon project.

**CivicFix — Report it. Route it. Resolve it.**

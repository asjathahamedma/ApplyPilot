# Architecture

ApplyPilot is a local-first desktop application. The Windows desktop launcher
starts a loopback-only FastAPI service and opens the React dashboard in a
webview. The Python service owns persistence and workflow decisions; the
dashboard communicates with its authenticated HTTP API and pending-action
WebSocket.

## Components

- **Desktop shell (`desktop/`)** starts the API, applies a single-instance
  guard, generates a per-launch API token, and opens the webview.
- **Backend (`backend/app/`)** provides FastAPI routes, Pydantic schemas,
  SQLAlchemy models, migrations, and workflow services.
- **Database** stores profiles, resumes and parsed resume data, Q&A answers,
  search configurations and runs, jobs, applications, tailored resumes,
  pending actions, settings, and logs.
- **Browser profile** is a dedicated visible Chromium profile, with Edge
  fallback. Platform login is manual. Searchers and handlers share browser
  infrastructure while keeping site selectors isolated.
- **Frontend (`frontend/`)** is a TypeScript/React dashboard. It presents
  workflow status and asks the user to resolve pending actions.
- **AI providers** are optional services used for structured parsing, search
  scoring, answer mapping, and tailoring. Provider output is validated before
  it is used.

## Data flow

1. The user configures a profile, resume, Q&A bank, and search preferences.
2. Searchers collect public job listings. Results are normalized, deduplicated,
   scored, and persisted. Exclusion rules and location mismatches hard-reject a
   result.
3. An application handler opens a job's apply flow in the dedicated browser.
   The generic form engine reads accessible labels and fills fields only from
   profile data or reviewed saved answers.
4. Uncertain, sensitive, verification, or submission decisions create a
   `PendingAction`. The linked workflow pauses until a human answer, approval,
   skip, or stop decision is recorded.
5. Resume tailoring compares generated content with the base resume and job
   context. Unsupported facts cause a retry and then a base-resume fallback;
   review modes require explicit approval before use.

## Persistence and privacy

The SQLite database and user files remain in the user's app-data directory by
default. Uploaded resumes, generated PDFs, browser state, and screenshots are
local files. API credentials and the optional Gmail app password are stored in
the operating-system credential store rather than the database. Full data
exports include workspace files but intentionally exclude OS credentials and
browser sessions.

The API binds to loopback and checks a per-launch token. The desktop shell owns
the browser profile and API lifecycle; the local API should not be exposed to
untrusted networks.

## Safety boundaries

- Human login and verification challenges; no CAPTCHA bypass.
- No fabricated answers: matching uses saved profile/Q&A content; low
  confidence pauses instead of inventing.
- Sensitive application questions are left to the user.
- Application submission requires a separate explicit approval.
- Gmail application email is sent only after review unless the user explicitly
  enables auto-pilot.
- Resume output is checked against the base resume and falls back when
  validation fails.

## Testing seams

Backend services accept SQLAlchemy sessions and browser page objects. Most
workflow/API tests use an in-memory SQLite database and deterministic browser
stubs. A Playwright integration test exercises fill, pause, resume, and
pre-submit approval against `backend/tests/fixtures/generic_multipart_form.html`
without contacting a remote site. Frontend interaction tests use Vitest and
jsdom.

# ApplyPilot Build Plan

| Phase | Status | Deliverables |
|---|---|---|
| 1. Skeleton | complete | Repository structure, SQLAlchemy/Alembic DB, FastAPI shell, desktop launcher, Vite/React dashboard |
| 2. Profile and wizard | complete | First-run setup, profile/Q&A/resume/search APIs and screens, keyring-backed secrets |
| 3. AI and resume parsing | complete | Provider abstraction, strict JSON, PDF parsing, tailoring-ready resume JSON |
| 4. Browser and accounts | complete | Dedicated persistent Chrome profile with Edge fallback, manual account sign-in/status, login detection |
| 5. Pending actions | complete | Pending-action CRUD/resolve API, authenticated WebSocket events, safe job pause, human-review modal and notifications |
| 6. Search and scoring | complete | Platform search orchestration, dedupe, scoring, queue and dashboard APIs |
| 7. Generic forms | complete | Label-driven form scanner, Q&A pipeline, screenshots and snapshots |
| 8. Platform handlers | complete | LinkedIn, Indeed, ATS, Glassdoor, Reed, TopJobs.lk and email flow |
| 9. Resume tailoring | complete | Per-job resume tailoring, no-fabrication validation, optional cover letters, approval review |
| 10. Dashboard | complete | All dashboard pages, themes, charts, logs and exports |
| 11. Packaging | complete | PyInstaller, Inno Setup, CI and GitHub Releases |
| 12. Tests and docs | complete | Backend/frontend/browser tests, documentation, and CI checks |

## Commit checkpoints
- [x] Commit Phase 1
- [x] Commit Phase 2
- [x] Commit Phase 3
- [x] Commit Phase 4
- [x] Commit Phase 5
- [x] Commit Phase 6
- [x] Commit Phase 7
- [x] Commit Phase 8
- [x] Commit Phase 9
- [x] Commit Phase 10
- [x] Commit Phase 11
- [x] Commit Phase 12

## Phase 1 delivery

- Added a Python project manifest, SQLAlchemy 2 models for the profile, resume,
  Q&A bank, search configuration, jobs, applications and answers, tailored
  resumes, pending actions, run logs, and settings, plus an initial Alembic
  migration.
- Added the local FastAPI health/status, jobs, pending-actions, profile, and
  settings endpoints. The desktop launcher starts a loopback-only API with a
  per-launch token, a single-instance lock, and the desktop webview.
- Added a Vite/React/TypeScript overview dashboard with Tailwind, TanStack
  Query, and Recharts, a Windows development script, and a resume-template
  placeholder. Runtime data defaults to `%APPDATA%/ApplyPilot` on Windows.
- Phase 1 is a runnable foundation only; platform automation and the later
  workflow phases are not included.

## Phase 2 delivery

- Added an onboarding wizard for resume upload, profile details, prefilled
  application answers, optional AI provider keys and Gmail app password, account
  connection placeholders, and an initial saved search.
- Added authenticated CRUD APIs and workspace screens for profile details,
  Q&A entries, resume files, and search preferences. Resume uploads are limited
  to PDF, Word, and RTF documents up to 20 MB and remain in local app data.
- Stored provider keys and the optional Gmail app password only through the
  operating-system keyring (Windows Credential Manager on Windows); insecure
  file keyring backends are rejected. Provider test buttons verify API access.
- Account sign-in, resume parsing, job discovery, and application automation
  remain future-phase work.

## Phase 3 delivery

- Added a provider abstraction with Groq as primary, Gemini as fallback, retry
  backoff, and strict Pydantic JSON validation.
- Added PyMuPDF-first PDF text extraction with pdfplumber fallback and AI
  conversion to a structured, tailoring-ready resume model.
- Added authenticated resume parsing, review, PDF rendering, and
  cover-letter placeholder endpoints using the fixed Jinja2 resume template.
- Added unit coverage for malformed JSON, unknown fields, and no-fabrication
  resume review. Platform automation, dashboard phases, and resume tailoring
  generation remain future-phase work.

## Phase 4 delivery

- Added a visible Playwright persistent browser profile under the local
  ApplyPilot app-data directory. It launches Chrome first and falls back to
  Edge, keeps platform sessions in the dedicated profile, and disables browser
  password saving.
- Added account connection/status APIs and UI for LinkedIn, Indeed, Glassdoor,
  Reed, and TopJobs.lk. Login opens the platform's sign-in page for manual use;
  ApplyPilot never collects account passwords.
- Added selector-based login checks and a common `login_required` pending-action
  hook for later platform handlers. Verification challenges are surfaced for
  the user to complete manually; no CAPTCHA bypass is implemented.
- Added focused coverage for account routes, login-state classification,
  pending login actions, and browser launch fallback. Application/search
  automation remains future-phase work.

## Phase 5 delivery

- Added authenticated pending-action create/read/update/delete and resolve APIs,
  including answer, save, skip, and stop decisions. Actions can carry a job or
  application, screenshot data, AI suggestions, question details, and expiry.
- Added a shared action service that marks linked jobs `needs_attention`,
  restores or stops them after a human decision, and keeps timed-out work
  stopped rather than silently resuming automation. Added a schema migration
  for the additional pending-action fields.
- Added an authenticated WebSocket event stream for action lifecycle changes.
  The dashboard opens a reusable review modal with screenshots, suggestions,
  answer editing, a configurable timeout, and success/error toast notifications.
- Added focused backend flow/API/WebSocket coverage. Job search and platform
  automation handlers remain future-phase work.

## Phase 6 delivery

- Added a background search orchestrator and concrete read-only searchers for
  LinkedIn, Indeed, Glassdoor, Reed, TopJobs.lk, and configurable generic boards.
  Platform selectors live in each platform's `selectors.py`; pagination follows
  all available result pages (up to the configurable safety limit) and job
  detail pages are read for full descriptions when available.
- Added normalized title/company/location deduplication and 0–100 scoring with
  hard exclusion/location rules plus optional Groq/Gemini AI scoring. Results
  persist as `found`, `scored`, `skipped`, `queued`, or `manual`; only jobs
  meeting the configured threshold enter the queued status.
- Added persistent search runs with start, pause, resume, and stop controls,
  progress counters, search history, source/status aggregates, average score,
  and dashboard APIs. The dashboard API clients are exposed in the frontend
  API module; dashboard page work remains in Phase 10.
- Added the `search_runs` migration and focused search/scoring/orchestration
  coverage. Searching reads public listings only; sign-in and verification
  challenges remain manual.

## Phase 7 delivery

- Added a generic Playwright form engine that scans accessible labels and
  supports text-like inputs, select menus, radio groups, checkboxes, textareas,
  and resume file uploads. It matches profile data and saved Q&A exactly or
  fuzzily, with optional AI mapping restricted to existing approved answers.
- Sensitive questions, low-confidence matches, unmatched options, and form
  validation failures create pending actions and pause the application. The
  engine traverses multi-step forms, records application answers and per-step
  screenshots/snapshots, and requires explicit human approval before submit.
- Added application form start/resume and answer APIs, persisted form state and
  snapshots with a schema migration, and fixture-based scanner/pause/resume
  coverage. Generic handling only; platform-specific application handlers are
  deferred to Phase 8.

## Phase 8 delivery

- Added a shared handler interface for login checks, searches, detail-page reads,
  and application flows, with site-specific implementations for LinkedIn,
  Indeed, Glassdoor, Reed, TopJobs.lk, Greenhouse, Lever, Workday, Ashby,
  SmartRecruiters, and a generic fallback. ATS handlers are also selected by
  job URL host when a result was collected as a generic listing.
- Added dedicated selectors for each handler. Apply entry points lead into the
  Phase 7 form workflow, which still pauses for sensitive or uncertain answers
  and requires explicit approval before final form submission. Login and
  verification challenges stop automation and create pending actions; search
  verification pauses the search run and creates a review action.
- Added TopJobs.lk application-email drafting. Gmail SMTP sends only after a
  pending-action approval, except when the `auto_pilot` setting is explicitly
  enabled. The review modal displays the recipient, subject, body, and resume
  attachment and requires an explicit SEND approval. The Gmail app password
  remains in the OS credential store.
- Added focused handler, verification-pause, TopJobs approval/auto-pilot, and
  ATS routing tests.

## Phase 9 delivery

- Added per-job AI resume tailoring using the existing fixed Jinja2 resume
  template and Playwright PDF renderer. Validation checks candidate identity
  and factual fields—including employers, titles, degrees, certifications,
  dates, tools, and skills—against the parsed base resume; unsupported output
  receives one regeneration attempt before the base resume is retained and a
  tailoring warning is logged.
- Persisted each tailored resume's structured JSON, PDF path, before/after
  section diff, optional validated cover letter, validation issues, and review
  state. Added authenticated generation, listing, PDF download, and approve or
  reject endpoints, plus a tailoring workspace with side-by-side changes.
- Added the `auto`, `tailor-and-ask`, and `never` modes. Application flows use
  the approved tailored PDF when appropriate, stop for human approval in
  `tailor-and-ask`, and otherwise preserve the base resume. Optional cover
  letters use the same no-fabrication validator.
- Added the `0006_resume_tailoring` migration and focused coverage for
  fabrication checks, retry and fallback behavior, PDF/JSON persistence,
  application approval, and cover-letter validation.

## Phase 10 delivery

- Completed the responsive dashboard with searchable/filterable job results and
  details, manual application creation, application tracking and answers,
  resume downloads, per-step screenshots, CSV export, and a needs-attention
  queue. Added job-search start, pause/resume, and stop controls.
- Added the platform and application-pipeline charts, activity logs, profile
  completeness, light/dark themes, and a GitHub release update-check banner.
  Completed workspace controls for Q&A JSON import/export and structured base
  resume editing alongside the tailored-resume review workspace.
- Added authenticated application listing/status/notes APIs, manual application
  creation, screenshot retrieval, application CSV and full JSON exports, logs,
  resume-content editing, and delete-all-data. Full exports include uploaded
  resumes and generated/screenshots files; OS credentials and browser sessions
  are intentionally excluded. Delete-all removes workspace files, browser
  sessions, records, and stored credentials.
- Added focused API coverage for manual applications, CSV and JSON export,
  screenshot retrieval, logs, and deletion. Verified the frontend production
  build and backend test suite.

## Phase 11 delivery

- Added a Windows PyInstaller bundle with the production frontend, resume
  template, pywebview resources, Playwright Python driver, and application
  metadata. The project version in `pyproject.toml` drives the API/UI version,
  installer, and release workflows.
- Added a Windows build script and Inno Setup installer that checks for and
  installs the Evergreen WebView2 Runtime when needed, plus a portable ZIP.
  Application data remains under the user's application-data directory.
- Added Windows CI and tagged GitHub Release workflows for tests, frontend
  compilation, packaging, and publishing both release assets. See
  `docs/packaging.md` for local packaging prerequisites and commands.

## Phase 12 delivery

- Added focused backend tests for Q&A matching, scoring rules and AI blending,
  no-fabrication validation, pending-action lifecycle safety, and SQLAlchemy
  model defaults, constraints, and deletion behavior.
- Added a Playwright Chromium integration test against the local generic-form
  fixture covering safe field filling, a sensitive-question pause and human
  resume, and explicit approval before submission. It skips locally when the
  Playwright browser executable is absent; Windows CI installs Chromium before
  running the test suite.
- Added Vitest/jsdom component tests for required human answers and explicit
  SEND confirmation for email approvals.
- Added the root README, documentation index, architecture and user guides,
  changelog, acceptance checklist, and CI workflow for backend lint/tests and
  frontend lint/tests/build.

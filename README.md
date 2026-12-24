# ApplyPilot

ApplyPilot is a Windows desktop assistant for organizing job searches and
applications. It keeps profile information, resumes, saved application answers,
browser sessions, and application records on the local machine.

## What it does

- Searches supported job boards and configurable public listings, deduplicates
  results, and scores them against saved search preferences.
- Uses a visible, dedicated browser profile for platform sign-in and generic
  application forms.
- Fills only answers grounded in the saved profile or reviewed Q&A bank. It
  pauses for human review when a question is sensitive, ambiguous, or
  unsupported.
- Supports resume tailoring with checks against the source resume. It does not
  submit applications without explicit approval.
- Exposes a local dashboard for jobs, applications, resumes, account status,
  pending actions, and activity.

ApplyPilot does not bypass CAPTCHAs or verification challenges, collect account
passwords, or silently submit applications. Review proposed answers and resume
changes before continuing.

## Run from source

Requirements: Python 3.11+, Node.js 22+, and npm.

```bash
python -m pip install -e ".[dev]"

# Terminal 1, from the repository root
python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

For the packaged-style desktop window, build the frontend with `npm run build`
and launch `python -m desktop.launcher` from the repository root. The desktop
API listens on loopback and requires a per-launch token. Development scripts
and Windows packaging instructions are in [docs/packaging.md](docs/packaging.md).
Application data defaults to the user's application-data directory on Windows.

## Test and build

```bash
python -m ruff check backend desktop
python -m pytest
cd frontend
npm run lint
npm test
npm run build
```

The browser integration test uses a local HTML fixture. It skips when a
Playwright Chromium executable is not installed; Windows CI installs Chromium
and runs it. No external job board is contacted by the test suite.

## Documentation

- [Documentation index](docs/README.md)
- [Architecture](docs/ARCHITECTURE.md)
- [User guide](docs/USER_GUIDE.md)
- [Acceptance checklist](docs/ACCEPTANCE_CHECKLIST.md)
- [Changelog](docs/CHANGELOG.md)
- [Engineering decisions](docs/DECISIONS.md)
- [Windows packaging](docs/packaging.md)

## Current scope

Supported search and application sites may change as their pages evolve.
Platform selectors are isolated by handler, and unsupported fields are left for
manual review. AI provider keys are optional and stored through the operating
system credential store. See the user guide for safety and privacy details.

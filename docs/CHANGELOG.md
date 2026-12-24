# Changelog

## 0.1.1

- Show the latest failed search error in Jobs and write search failures to the
  application run log, so browser startup and navigation issues are visible.
- Show guidance when a search completes without finding jobs.

## 0.1.0 — Phase 12

- Reordered first-run setup so users can configure an AI provider before
  parsing a PDF resume; extracted contact and summary details now prefill the
  editable profile fields.
- Clarified that account sessions use ApplyPilot's separate persistent browser
  profile and that everyday Chrome sessions are not shared.
- Fixed first-run searches so they save an active, supported platform, added
  guidance for older draft searches, and expanded LinkedIn sign-in detection.
- Added focused backend tests for Q&A matching, hard search-scoring rules,
  no-fabrication validation, database constraints/defaults, and the existing
  pending-action safety flow.
- Added a Playwright fixture integration for generic form filling, human pause
  and resume, and final submission approval.
- Added Vitest tests for pending-action answer validation and explicit email
  approval.
- Added user, architecture, acceptance, and repository documentation and wired
  lint, tests, and frontend build into CI.

## Earlier milestones

- **Phase 11:** Windows PyInstaller bundle, Inno Setup installer, portable
  archive, Windows CI, and GitHub Release workflow.
- **Phase 10:** dashboard workspaces, charts, logs, exports, and deletion.
- **Phase 9:** resume tailoring, no-fabrication checks, review and fallback.
- **Phase 8:** site-specific search/application handlers and approved email
  workflow.
- **Phase 7:** generic multi-step form scanning and safe fill.
- **Phase 6:** public job search, deduplication, scoring, and queue.
- **Phase 5:** pending-action review, workflow pause, and WebSocket updates.
- **Phase 4:** dedicated browser profile and manual account sign-in.
- **Phase 3:** AI provider abstraction and resume parsing.
- **Phase 2:** setup wizard and profile, Q&A, resume, and search APIs.
- **Phase 1:** application skeleton, local database, API, and dashboard.

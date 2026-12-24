# Phase 12 acceptance checklist

## Coverage

- [x] Backend QA matching is tested for relevant saved answers and unrelated
  questions that must not receive a fabricated match.
- [x] Search scoring is tested for hard exclusions, location mismatches, score
  clamping, and deterministic/AI score blending.
- [x] Resume tailoring validation is tested for unsupported employment facts
  and skills, alongside existing retry/fallback and cover-letter tests.
- [x] Pending actions are tested for API authorization, lifecycle decisions,
  job pause/resume/stop behavior, WebSocket notifications, and timeout safety.
- [x] SQLAlchemy model defaults, uniqueness, and delete behavior are exercised
  against SQLite.
- [x] A real Playwright browser runs the generic-form local HTML fixture through
  field fill, human pause/resume, and pre-submit approval.
- [x] Vitest covers answer-required and explicit email SEND confirmation.

## Documentation and CI

- [x] Root README and documentation index are present.
- [x] Architecture, user guide, changelog, and engineering decisions are
  documented.
- [x] Build plan marks all twelve phases complete and records Phase 12.
- [x] CI runs Python lint/tests and frontend lint/tests/build.
- [x] Windows CI installs Playwright Chromium and runs browser integration tests.

## Validation notes

Run the commands listed in the root README. The browser integration test skips
when Chromium is absent from the local Playwright installation; Windows CI
installs Chromium before running the suite. No test submits a real application
or contacts an external job site.

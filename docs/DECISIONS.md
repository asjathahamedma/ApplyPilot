# Engineering Decisions

- Local application data is stored under `%APPDATA%/ApplyPilot`.
- The FastAPI server is loopback-only and protected by a random per-launch token.
- Browser automation uses a dedicated persistent Chrome profile with Edge fallback.
- Credentials and API secrets are stored through Windows Credential Manager via `keyring`.
- Co-pilot submission mode is the default; sensitive actions always require human review.
- Platform CSS/text selectors live in each platform's `selectors.py`.
- The fixed resume HTML/CSS template is used for every base or tailored PDF.

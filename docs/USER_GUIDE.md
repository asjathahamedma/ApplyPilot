# User guide

## First launch

Open ApplyPilot from the installed Windows application or start the desktop
entry point during development. Complete the setup wizard:

1. Upload a PDF resume. Word and RTF files can be stored, but automatic parsing
   currently requires PDF.
2. Optionally configure and test Groq or Gemini. A configured key is required
   to parse the resume and prefill profile details; review the extracted values
   and correct them before saving.
3. Add any missing name, contact details, location, and professional summary.
4. Add answers to common application questions. Keep these accurate and review
   them before saving.
5. Sign in to job sites in ApplyPilot's dedicated browser, then configure the
   first search.

AI parsing is optional. Without an AI key, enter profile details manually.
Secrets are stored in the operating-system credential store.

## Connect job-board accounts

Open **Accounts** and choose a platform to sign in in the dedicated visible
browser. This profile is separate from your everyday Chrome profile. Sign in
there once; later searches reuse the saved ApplyPilot browser profile. Signing in
to your everyday Chrome window does not share its session. Complete login and
any verification yourself, then click **Check sign-in** in ApplyPilot. A
successful sign-in is confirmed in the account status. ApplyPilot does not ask
for or store platform passwords. Do not use the dedicated profile for unrelated
browsing.

## Search and review jobs

In **Search settings**, choose a site, enter role keywords, and mark the search
active. Then open **Jobs**, select that saved search, and press **Start**.
Results include the source, score, and scoring reasons. Adjust the search
configuration if results are too broad or narrow. Use filters to exclude
unwanted terms. Search is limited to public job listings; verification
challenges pause the run for manual review.

You can queue an appropriate result or create an application manually. Search
does not apply to jobs automatically.

## Complete an application

Start an application from a job or the manual-apply workspace. ApplyPilot opens
the application in its visible browser and fills fields only when it can match
them to profile data or an existing saved answer.

Review actions may appear for:

- sensitive or personal eligibility questions;
- missing, ambiguous, or low-confidence answers;
- verification and login challenges;
- unsupported form controls or validation errors;
- tailored-resume review; and
- the final application submission.

Read each prompt and any screenshot carefully. Enter or approve your own
response, then resume the form. You may skip or stop. Submission is a separate
approval step; the application is not sent before you explicitly confirm it.

## Resume tailoring and email

Tailoring modes are **never**, **auto**, and **tailor-and-ask**. Generated
content is compared with the saved base resume, including experience, education,
skills, dates, and other factual details. Unsupported content is rejected,
retried once, and replaced with the base resume if it still fails. Inspect
changes before approving a tailored resume.

TopJobs.lk email drafts are presented for review. Sending requires an explicit
SEND approval unless you intentionally enable auto-pilot in settings. An email
app password is kept in the operating-system credential store.

## Manage your data

Use **Profile**, **Q&A bank**, **Resumes**, and **Tailoring** to inspect or edit
saved information. Applications, notes, saved answers, screenshots, and logs
are available in their respective workspaces. Use the export controls to create
CSV or JSON exports. Full JSON exports include local workspace files; they do
not include stored credentials or browser sessions.

Delete-all-data permanently removes workspace records and files, browser
sessions, and stored credentials. Export anything you need before using it.

## Troubleshooting

- **Browser fails to open:** confirm Chrome or Edge is installed and restart
  ApplyPilot. The app uses a separate browser profile.
- **A form pauses:** read the pending-action message and screenshot, provide a
  human answer or stop. Paused forms do not silently continue.
- **No answer is filled:** review the profile and Q&A bank. Add a truthful
  saved answer if appropriate; never rely on an inferred response for a
  sensitive question.
- **Search is empty:** check keywords, locations, selected platforms, and
  exclusions. Site markup and access may change.
- **Tailoring falls back to the base resume:** inspect the reported validation
  issues and correct source data if needed. Do not approve unsupported facts.
- **Development browser integration is skipped:** install Playwright Chromium
  with `python -m playwright install chromium`; Windows CI does this
  automatically.

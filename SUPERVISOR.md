# Furora Haven Supervisor

## Operating mode

The Supervisor is a hybrid, read-only monitor:
- Deterministic Python checks inspect recent GitHub Actions runs and Queue status counts.
- The existing Gemini API key provides advisory summaries when available.
- Telegram receives a report when a recent anomaly is detected, or on manual workflow dispatch.

## Safety boundary

The Supervisor uses GitHub actions: read and contents: read permissions and Google Sheets spreadsheets.readonly scope. It never writes to Google Sheets, Story History, Queue, Duplicate Locks, or Story Locks. It cannot dispatch or rerun workflows, approve rows, publish videos, change secrets, or edit repository files. Gemini output is advisory and cannot override deterministic checks or existing publishing compliance gates.

The Supervisor intentionally does not automatically retry a failed generation run. A cancelled run may be manually cancelled or may have hit a timeout; inspect its job logs before deciding. A long cancelled run is reported as a possible timeout, not a confirmed root cause.

## Schedule and cost

GitHub Actions runs the monitor every six hours and supports manual dispatch. It is not an always-on process. It reuses the repository's existing Python dependencies, Gemini API key, Google Sheets service account, GitHub token, and Telegram bot. No paid service or new secret is required. Gemini may be unavailable or rate-limited; deterministic monitoring still runs.

## Installation

No new Google Sheet columns or Apps Script deployment changes are required. Ensure existing repository secrets GOOGLE_CREDENTIALS, SHEET_ID, GEMINI_API_KEY, TELEGRAM_BOT_TOKEN, and TELEGRAM_CHAT_ID are configured. Missing Gemini or Telegram configuration does not prevent deterministic monitoring.

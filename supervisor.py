"""Read-only hybrid AI supervisor for Furora Haven.
Deterministic checks own safety decisions; Gemini only summarizes findings.
This module never edits Sheets, queue/history/locks, repository files, workflows, or publishes/retries content.
"""
import html, json, os, sys
from datetime import datetime, timedelta, timezone

REPO = os.environ.get("GITHUB_REPOSITORY", "motiurinfofurora/furora-haven-bot").strip()
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
GOOGLE_CREDENTIALS = os.environ.get("GOOGLE_CREDENTIALS", "").strip()
SHEET_ID = os.environ.get("SHEET_ID", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
GITHUB_API = "https://api.github.com"
GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.1-flash-lite"]
ACTIVE_STALE_MINUTES = 50
LONG_CANCEL_MINUTES = 18
ALERT_RECENCY_HOURS = 7
WATCHED_WORKFLOWS = {
    "Generate Furora Haven Video",
    "Publish Furora Haven (YouTube, Facebook, Instagram, TikTok via Buffer)",
    "Furora Haven Analytics & Auto-Comment",
}


def parse_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def analyze_workflow_runs(runs, now=None):
    """Return deterministic alerts and a compact, non-sensitive run summary."""
    now = now or datetime.now(timezone.utc)
    alerts, recent_anomaly, summary = [], False, []
    for run in runs[:30]:
        name = str(run.get("name") or run.get("path") or "Unknown workflow")
        status = str(run.get("status") or "unknown").lower()
        conclusion = str(run.get("conclusion") or "").lower()
        created, updated = parse_time(run.get("created_at")), parse_time(run.get("updated_at"))
        started = parse_time(run.get("run_started_at")) or created
        age = (now - started).total_seconds() / 60 if started else None
        duration = (updated - started).total_seconds() / 60 if updated and started else None
        summary.append({
            "workflow": name[:100], "status": status, "conclusion": conclusion or None,
            "age_minutes": round(age, 1) if age is not None else None,
            "duration_minutes": round(duration, 1) if duration is not None else None,
        })
        if status in {"queued", "in_progress", "waiting", "pending"} and age is not None and age >= ACTIVE_STALE_MINUTES:
            alerts.append(f"{name}: still {status} after {int(age)} minutes; inspect the run before retrying.")
            recent_anomaly = True
        if status == "completed" and conclusion in {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}:
            detail = f"{name}: completed with {conclusion}."
            if conclusion == "cancelled" and duration is not None and duration >= LONG_CANCEL_MINUTES:
                detail += f" It ran for about {int(duration)} minutes; timeout is possible, but cancellation reason is not confirmed."
            alerts.append(detail)
            if created and now - created <= timedelta(hours=ALERT_RECENCY_HOURS):
                recent_anomaly = True
    return {"alerts": alerts, "runs": summary, "recent_anomaly": recent_anomaly}


def read_queue_summary():
    """Read only Queue Status counts; never fetch or expose story text."""
    if not GOOGLE_CREDENTIALS or not SHEET_ID:
        return {"available": False, "reason": "Google Sheets credentials are not configured."}
    try:
        import gspread
        from google.oauth2.service_account import Credentials
        credentials = Credentials.from_service_account_info(
            json.loads(GOOGLE_CREDENTIALS),
            scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
        )
        ws = gspread.authorize(credentials).open_by_key(SHEET_ID).worksheet("Furora_Queue")
        headers = [str(v).strip() for v in ws.row_values(1)]
        if "Status" not in headers:
            return {"available": False, "reason": "Furora_Queue has no Status column."}
        values = ws.col_values(headers.index("Status") + 1)[1:]
        counts = {}
        for value in values:
            key = str(value).strip().upper() or "BLANK"
            counts[key] = counts.get(key, 0) + 1
        return {"available": True, "total_rows": len(values), "status_counts": counts}
    except Exception as exc:
        return {"available": False, "reason": f"Google Sheets read failed: {type(exc).__name__}: {str(exc)[:180]}"}


def fetch_recent_runs():
    import requests
    if not GITHUB_TOKEN:
        raise RuntimeError("GITHUB_TOKEN is missing; Actions monitoring is unavailable.")
    response = requests.get(
        f"{GITHUB_API}/repos/{REPO}/actions/runs",
        headers={"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"},
        params={"per_page": 30}, timeout=25,
    )
    response.raise_for_status()
    runs = response.json().get("workflow_runs")
    if not isinstance(runs, list):
        raise RuntimeError("GitHub Actions API returned an unexpected response.")
    return runs


def gemini_assessment(report):
    import requests
    """Gemini is advisory only; malformed or unavailable output is ignored."""
    if not GEMINI_API_KEY:
        return {"available": False, "summary": "Gemini unavailable; deterministic monitoring only.", "recommendations": []}
    compact = {k: report.get(k) for k in ("alerts", "runs", "queue", "configuration")}
    prompt = (
        "You are a cautious, read-only operations advisor for Furora Haven. Analyze only supplied facts; never invent root causes. "
        "A cancelled run is not proof of a code defect; a long cancelled run may indicate timeout but is unconfirmed. "
        "Never recommend deleting or rewriting Queue, Story History, Story Locks, Duplicate Locks, approvals, or content. "
        "Never recommend automatic retries, workflow dispatches, publishing, secret changes, or code edits. "
        "Return JSON: summary (max 60 words), priority (LOW/MEDIUM/HIGH), recommendations (max 4 safe manual read-only diagnostic steps). "
        + json.dumps(compact, ensure_ascii=False)
    )
    for model in GEMINI_MODELS:
        try:
            response = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": GEMINI_API_KEY},
                json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}},
                timeout=30,
            )
            if response.status_code != 200:
                continue
            parts = response.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
            raw = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought"))
            fence = chr(96) * 3
            parsed = json.loads(raw.replace(fence + "json", "").replace(fence, "").strip())
            priority = str(parsed.get("priority", "MEDIUM")).upper()
            if priority not in {"LOW", "MEDIUM", "HIGH"}:
                priority = "MEDIUM"
            items = parsed.get("recommendations", [])
            if not isinstance(items, list):
                items = []
            return {"available": True, "model": model, "summary": str(parsed.get("summary", "Monitoring completed."))[:500],
                    "priority": priority, "recommendations": [str(x)[:220] for x in items[:4]]}
        except Exception:
            continue
    return {"available": False, "summary": "Gemini assessment unavailable; deterministic monitoring only.", "recommendations": []}


def send_telegram_report(report):
    import requests
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return False
    ai = report.get("ai_assessment", {})
    lines = ["🛡️ <b>Furora Haven Supervisor</b>",
             f"Priority: <b>{html.escape(str(ai.get('priority', 'MEDIUM')))}</b>",
             html.escape(str(ai.get("summary", "Monitoring completed."))[:500])]
    if report.get("alerts"):
        lines += ["\n<b>Detected alerts</b>"] + ["• " + html.escape(str(x)[:350]) for x in report["alerts"][:8]]
    recs = ai.get("recommendations", [])
    if recs:
        lines += ["\n<b>Safe manual checks</b>"] + ["• " + html.escape(str(x)[:250]) for x in recs[:4]]
    lines.append("\nNo queue, story, lock, workflow, or publishing action was changed.")
    response = requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
        data={"chat_id": TELEGRAM_CHAT_ID, "text": "\n".join(lines), "parse_mode": "HTML",
              "disable_web_page_preview": True}, timeout=20,
    )
    response.raise_for_status()
    return bool(response.json().get("ok"))


def main():
    now = datetime.now(timezone.utc)
    report = {
        "checked_at_utc": now.isoformat(), "repository": REPO, "mode": "hybrid_read_only",
        "alerts": [], "runs": [], "queue": read_queue_summary(),
        "configuration": {"github_token_present": bool(GITHUB_TOKEN),
                          "google_sheets_configured": bool(GOOGLE_CREDENTIALS and SHEET_ID),
                          "gemini_key_present": bool(GEMINI_API_KEY),
                          "telegram_configured": bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)},
    }
    if not report["queue"].get("available"):
        report["alerts"].append(report["queue"].get("reason", "Queue status unavailable."))
    try:
        runs = fetch_recent_runs()
        watched = [r for r in runs if str(r.get("name") or "") in WATCHED_WORKFLOWS]
        analyzed = analyze_workflow_runs(watched, now=now)
        report["alerts"].extend(analyzed["alerts"])
        report["runs"] = analyzed["runs"]
        report["recent_anomaly"] = analyzed["recent_anomaly"]
    except Exception as exc:
        report["alerts"].append(f"GitHub Actions read failed: {type(exc).__name__}: {str(exc)[:180]}")
        report["recent_anomaly"] = True
    report["ai_assessment"] = gemini_assessment(report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    manual = os.environ.get("GITHUB_EVENT_NAME", "") == "workflow_dispatch"
    if report["alerts"] and (report.get("recent_anomaly") or manual):
        try:
            send_telegram_report(report)
        except Exception as exc:
            print(f"Telegram report delivery failed: {type(exc).__name__}: {str(exc)[:180]}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

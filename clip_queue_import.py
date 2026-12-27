#!/usr/bin/env python3
"""Import a Telegram-approved Clip Mode edit into the existing Furora_Queue.

The Telegram Approve Edit action is the operator's publishing authorization.
Clip Mode uses the existing publisher; Story Mode retains its separate compliance gate.
"""
import json
import os
from datetime import datetime, timedelta, timezone

import gspread
import requests
from google.oauth2.service_account import Credentials

REPO = os.environ["GITHUB_REPOSITORY"]
BATCH = os.environ["BATCH_ID"]
TOKEN = os.environ["GITHUB_TOKEN"]
SHEET_ID = os.environ["SHEET_ID"]
CREDS_JSON = os.environ["GOOGLE_CREDENTIALS"]
TAG = f"clip-{BATCH}"
CLIP_SHEET = "Furora_Clip_Queue"
QUEUE_SHEET = "Furora_Queue"


def api_get(url):
    response = requests.get(url, headers={
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }, timeout=30)
    response.raise_for_status()
    return response.json()


def next_slot(settings_ws, queue_ws, headers):
    settings = {}
    try:
        for row in settings_ws.get_all_values()[1:]:
            if len(row) >= 2 and row[0].strip():
                settings[row[0].strip()] = row[1].strip()
    except Exception:
        pass
    windows = []
    for value in settings.get("peak_windows_utc", "14:00,18:30,22:30").split(","):
        value = value.strip()
        try:
            hour, minute = map(int, value.split(":"))
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                windows.append((hour, minute))
        except Exception:
            continue
    if not windows:
        windows = [(14, 0), (18, 30), (22, 30)]

    now = datetime.now(timezone.utc)
    candidates = []
    for day_offset in range(3):
        day = (now + timedelta(days=day_offset)).date()
        for hour, minute in windows:
            candidate = datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)
            if candidate >= now + timedelta(minutes=5):
                candidates.append(candidate)
    if not candidates:
        raise RuntimeError("Could not calculate a valid future UTC publish slot.")
    proposed = min(candidates)

    hmap = {str(h).strip(): i for i, h in enumerate(headers)}
    slot_i, status_i = hmap.get("Target Publish Slot (UTC)"), hmap.get("Status")
    if slot_i is not None and status_i is not None:
        values = queue_ws.get_all_values()
        latest = None
        for row in values[1:]:
            status = row[status_i].strip().upper() if status_i < len(row) else ""
            raw = row[slot_i].strip() if slot_i < len(row) else ""
            if status != "SCHEDULED" or not raw:
                continue
            try:
                parsed = datetime.strptime(raw.replace(" UTC", "").strip(), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
                if latest is None or parsed > latest:
                    latest = parsed
            except ValueError:
                continue
        gap = max(15, int(settings.get("stagger_minutes", "90") or "90"))
        if latest:
            anchor = max(latest, now)
            proposed = anchor + timedelta(minutes=gap)
    return proposed.strftime("%Y-%m-%d %H:%M UTC")


def main():
    if not BATCH or not all(c.isalnum() or c in "_-" for c in BATCH):
        raise RuntimeError("Invalid Clip Mode batch ID.")
    release = api_get(f"https://api.github.com/repos/{REPO}/releases/tags/{TAG}")
    assets = {a["name"]: a["browser_download_url"] for a in release.get("assets", [])}
    video_name = f"{BATCH}_preview.mp4"
    story_name = f"{BATCH}_story.json"
    if video_name not in assets or story_name not in assets:
        raise RuntimeError("The permanent Release is missing the approved MP4 or story metadata asset.")
    story_response = requests.get(assets[story_name], timeout=45)
    story_response.raise_for_status()
    payload = story_response.json()
    story = payload.get("story") or {}
    analysis = payload.get("analysis") or []
    title = str(story.get("title") or "Furora Haven Animal Moment").strip()[:180]
    evidence = str(story.get("evidence_summary") or "Footage-grounded animal moment").strip()
    voiceover = str(story.get("voiceover") or "").strip()
    if not evidence:
        evidence = "Footage-grounded animal moment"

    creds = Credentials.from_service_account_info(
        json.loads(CREDS_JSON),
        scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"],
    )
    ss = gspread.authorize(creds).open_by_key(SHEET_ID)
    queue = ss.worksheet(QUEUE_SHEET)
    headers = [str(h).strip() for h in queue.row_values(1)]
    required = [
        "Story ID", "Date Added", "Story Topic", "Content Mood", "Shorts Title",
        "Voiceover Script", "Action & Visual Prompts", "Pixabay Keywords", "AI Disclosure",
        "Status", "Video Status", "Approval Status", "Target Publish Slot (UTC)",
        "Release ID", "Video URL", "YouTube Status", "Facebook Status", "Instagram Status",
        "Compliance Status", "Safety Check", "Originality Check", "Copyright Check",
        "Metadata Check", "Platform Preflight", "Compliance Issues",
    ]
    missing = [name for name in required if name not in headers]
    if missing:
        raise RuntimeError("Furora_Queue missing required columns: " + ", ".join(missing))

    # Preflight the source Clip Queue row before creating any Furora_Queue record.
    clip = ss.worksheet(CLIP_SHEET)
    clip_headers = [str(h).strip() for h in clip.row_values(1)]
    required_clip = ["Batch ID", "Status", "Approval Status", "Publish Status"]
    missing_clip = [name for name in required_clip if name not in clip_headers]
    if missing_clip:
        raise RuntimeError("Furora_Clip_Queue missing required columns: " + ", ".join(missing_clip))
    cmap = {h: i + 1 for i, h in enumerate(clip_headers)}
    clip_rows = clip.get_all_values()
    matching_clip_rows = [
        row_num for row_num, row in enumerate(clip_rows[1:], start=2)
        if cmap["Batch ID"] - 1 < len(row) and row[cmap["Batch ID"] - 1].strip() == BATCH
    ]
    if not matching_clip_rows:
        raise RuntimeError(
            f"No Furora_Clip_Queue rows found for batch {BATCH}. "
            "No Furora_Queue row was created."
        )

    # A Telegram media album intentionally creates one intake row per source clip.
    # Validate every row in the batch, then import the edited album as ONE publishable video.
    invalid_rows = []
    for clip_row in matching_clip_rows:
        clip_values = clip_rows[clip_row - 1]
        approval = clip_values[cmap["Approval Status"] - 1].strip().upper()
        clip_status = clip_values[cmap["Status"] - 1].strip().upper()
        if approval != "APPROVED" or clip_status not in {"ARCHIVE_QUEUED", "QUEUED_FOR_PUBLISH"}:
            invalid_rows.append(
                f"row {clip_row}: Approval Status={approval or 'MISSING'}, "
                f"Status={clip_status or 'MISSING'}"
            )
    if invalid_rows:
        raise RuntimeError(
            f"Clip batch {BATCH} is not fully approved for archive: "
            + "; ".join(invalid_rows[:8])
            + ". No Furora_Queue row was created."
        )
    if "Furora Queue Row" not in cmap:
        clip.add_cols(1)
        clip.update_cell(1, len(clip_headers) + 1, "Furora Queue Row")
        cmap["Furora Queue Row"] = len(clip_headers) + 1

    story_id = "FH_CLIP_" + BATCH
    existing = queue.get_all_values()
    story_col = headers.index("Story ID")
    existing_row = next((i + 1 for i, row in enumerate(existing[1:], start=2)
                         if story_col < len(row) and row[story_col].strip() == story_id), None)
    if existing_row:
        queue_row = existing_row
    else:
        settings_ws = ss.worksheet("Furora_Settings")
        slot = next_slot(settings_ws, queue, headers)
        record = {
            "Story ID": story_id,
            "Date Added": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "Story Topic": evidence[:1000],
            "Content Mood": "heartwarming",
            "Shorts Title": title,
            "Voiceover Script": voiceover,
            "Action & Visual Prompts": json.dumps(analysis, ensure_ascii=False),
            "Pixabay Keywords": "Clip Mode approved footage",
            "AI Disclosure": "AI_ASSISTED_DISCLOSE",
            "Status": "FORCE_PUBLISH",
            "Video Status": "READY",
            "Approval Status": "APPROVED",
            "Target Publish Slot (UTC)": slot,
            "Release ID": str(release["id"]),
            "Video URL": assets[video_name],
            "YouTube Status": "PENDING",
            "Facebook Status": "PENDING",
            "Instagram Status": "PENDING",
            "TikTok Status": "PENDING",
            "Cleanup Status": "WAITING",
            "Compliance Status": "NOT_REQUIRED",
            "Safety Check": "NOT_REQUIRED",
            "Originality Check": "NOT_REQUIRED",
            "Copyright Check": "NOT_REQUIRED",
            "Metadata Check": "NOT_REQUIRED",
            "Platform Preflight": "NOT_REQUIRED",
            "Compliance Issues": "Telegram operator approved this Clip Mode video for publishing.",
            "Last Error": "",
        }
        row_values = [record.get(header, "") for header in headers]
        queue.append_row(row_values, value_input_option="USER_ENTERED")
        queue_row = len(queue.get_all_values())

    # Telegram approval is the explicit operator authorization for this Clip Mode item.
    # Update existing rows too, so an idempotent retry cannot leave the item blocked.
    queue.update_cell(queue_row, headers.index("Status") + 1, "FORCE_PUBLISH")
    queue.update_cell(queue_row, headers.index("Approval Status") + 1, "APPROVED")
    queue.update_cell(queue_row, headers.index("Compliance Status") + 1, "NOT_REQUIRED")
    queue.update_cell(queue_row, headers.index("Compliance Issues") + 1,
                      "Telegram operator approved this Clip Mode video for publishing.")

    # Sync every source clip row only after the single edited video is safely saved.
    for clip_row in matching_clip_rows:
        clip.update_cell(clip_row, cmap["Status"], "QUEUED_FOR_PUBLISH")
        clip.update_cell(clip_row, cmap["Publish Status"], "APPROVED_FOR_PUBLISH")
        clip.update_cell(clip_row, cmap["Furora Queue Row"], queue_row)
        if cmap.get("Last Error"):
            clip.update_cell(clip_row, cmap["Last Error"], "")

    print(
        f"CLIP_IMPORTED batch={BATCH} source_clip_rows={len(matching_clip_rows)} "
        f"queue_row={queue_row} status=FORCE_PUBLISH approval=TELEGRAM compliance=NOT_REQUIRED release_id={release['id']}"
    )


if __name__ == "__main__":
    main()

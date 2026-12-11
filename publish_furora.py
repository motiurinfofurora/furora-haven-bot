"""
Furora Haven publisher with a fail-closed Compliance Gate.
Only queue rows whose Compliance Status is exactly PASS can publish.
A forced row selection does not override this requirement.
"""

import os
import re
import json
import time
import subprocess
from datetime import datetime, timezone, timedelta
import requests
import gspread
from google.oauth2.service_account import Credentials as ServiceCredentials
from google.oauth2.credentials import Credentials as UserCredentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

QUEUE_SHEET = "Furora_Queue"
SETTINGS_SHEET = "Furora_Settings"

SHEET_ID = os.environ.get("SHEET_ID")
GOOGLE_CREDS_JSON = os.environ.get("GOOGLE_CREDENTIALS")
YOUTUBE_OAUTH_TOKEN = os.environ.get("YOUTUBE_OAUTH_TOKEN")
FB_PAGE_ID = os.environ.get("FB_PAGE_ID")
FB_PAGE_ACCESS_TOKEN = os.environ.get("FB_PAGE_ACCESS_TOKEN")
IG_USER_ID = os.environ.get("IG_USER_ID")
IG_ACCESS_TOKEN = os.environ.get("IG_ACCESS_TOKEN") or FB_PAGE_ACCESS_TOKEN
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")
GITHUB_REPO = os.environ.get("GITHUB_REPOSITORY", "motiurinfofurora/furora-haven-bot")
FORCE_ROW = os.environ.get("FORCE_ROW", "").strip()

GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.1-flash-lite"]


def get_spreadsheet():
    if not GOOGLE_CREDS_JSON or not SHEET_ID:
        raise RuntimeError("GOOGLE_CREDENTIALS or SHEET_ID is missing.")
    creds = ServiceCredentials.from_service_account_info(
        json.loads(GOOGLE_CREDS_JSON),
        scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    )
    return gspread.authorize(creds).open_by_key(SHEET_ID)


def get_settings(ss):
    defaults = {"daily_publish_limit": 2, "max_daily_cap": 3, "stagger_minutes": 90}
    try:
        ws = ss.worksheet(SETTINGS_SHEET)
        for r in ws.get_all_values()[1:]:
            if len(r) >= 2 and r[0].strip():
                defaults[r[0].strip()] = r[1].strip()
    except Exception:
        pass
    return defaults


def get_header_map(ws):
    return {h.strip(): i + 1 for i, h in enumerate(ws.row_values(1))}


def get_val(row, hmap, col, default=""):
    idx = hmap.get(col, 0) - 1
    return row[idx].strip() if 0 <= idx < len(row) else default


def update_cells(ws, row_num, hmap, updates):
    cells = [gspread.Cell(row=row_num, col=hmap[k], value=str(v)) for k, v in updates.items() if k in hmap]
    if cells:
        ws.update_cells(cells)


def should_disclose_ai(disclosure_flag: str, topic: str, mood: str) -> bool:
    """
    Only enables synthetic/AI disclosure when explicitly flagged or when story/mood
    involves AI-generated scenes/audio, avoiding unnecessary labels on authentic clips.
    """
    flag = (disclosure_flag or "").strip().upper()
    if flag in {"NONE", "OFF", "NO", "FALSE", "ORGANIC"}:
        return False
    if flag in {"SYNTHETIC", "AI_GENERATED", "FORCE_AI", "TRUE"}:
        return True
    combined = f"{topic} {mood}".lower()
    return any(term in combined for term in ("ai-generated", "synthetic", "flow", "veo", "generated scene"))


def generate_platform_metadata(raw_title: str, script_text: str, disclose_ai: bool):
    ai_line = "\n(Includes synthetic/AI-assisted visual or audio elements.)" if disclose_ai else ""
    fallback = {
        "yt_title": f"{raw_title[:85]} #Shorts",
        "yt_desc": f"{raw_title}\n\nHeartwarming & playful animal moments from Furora Haven.{ai_line}\n\n#Shorts #FuroraHaven #Animals #CutePets",
        "yt_tags": ["Furora Haven", "cute animals", "heartwarming animals", "pet moments", "animal shorts"],
        "fb_caption": f"{raw_title} 🐾\n\nDaily heartwarming & playful animal moments from Furora Haven.{ai_line}\n#FuroraHaven #CuteAnimals #Heartwarming #PetLovers",
        "ig_caption": f"{raw_title} 🐾✨{ai_line}\n\n#FuroraHaven #AnimalLovers #CutePets #Reels #Heartwarming",
    }
    if not GEMINI_API_KEY:
        return fallback

    prompt = (
        "Generate platform-distinct, natural, non-spammy metadata for 'Furora Haven' targeting a broad US audience.\n"
        f"Title: {raw_title}\nScript: {script_text}\n"
        f"Synthetic/AI disclosure active: {str(disclose_ai).lower()}\n"
        "Avoid repetitive clickbait or excessive hashtags. "
        "Return ONLY valid JSON with keys: yt_title (<=85 chars + #Shorts), yt_desc, yt_tags (list of 8-10 strings), "
        "fb_caption (distinct phrasing + 3-4 hashtags), ig_caption (distinct phrasing + 4-5 hashtags)."
    )
    for model in GEMINI_MODELS:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
            res = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=25)
            if res.status_code != 200:
                continue
            parts = res.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
            txt = "".join(p.get("text", "") for p in parts if not p.get("thought")).replace("```json", "").replace("```", "").strip()
            data = json.loads(txt)
            yt_desc = str(data.get("yt_desc", fallback["yt_desc"]))
            if disclose_ai and "synthetic" not in yt_desc.lower() and "ai-assisted" not in yt_desc.lower():
                yt_desc = f"{yt_desc}\n{ai_line.strip()}"
            return {
                "yt_title": str(data.get("yt_title", fallback["yt_title"]))[:95],
                "yt_desc": yt_desc[:4500],
                "yt_tags": [str(t).strip() for t in data.get("yt_tags", fallback["yt_tags"]) if str(t).strip()][:10],
                "fb_caption": str(data.get("fb_caption", fallback["fb_caption"]))[:2000],
                "ig_caption": str(data.get("ig_caption", fallback["ig_caption"]))[:2000],
            }
        except Exception:
            continue
    return fallback


def create_unique_platform_variant(master_mp4: str, platform_tag: str, out_mp4: str):
    gamma_map = {"yt": "1.00", "fb": "1.01", "ig": "0.99"}
    g = gamma_map.get(platform_tag, "1.00")
    subprocess.run(
        [
            "ffmpeg", "-y", "-threads", "2", "-i", master_mp4,
            "-vf", f"eq=gamma={g}",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-c:a", "copy", out_mp4
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def publish_youtube(video_path: str, meta: dict, disclose_ai: bool) -> str:
    if not YOUTUBE_OAUTH_TOKEN:
        raise ValueError("YOUTUBE_OAUTH_TOKEN missing.")
    creds = UserCredentials.from_authorized_user_info(json.loads(YOUTUBE_OAUTH_TOKEN))
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": meta["yt_title"],
            "description": meta["yt_desc"],
            "tags": meta["yt_tags"],
            "categoryId": "15"
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": bool(disclose_ai)
        }
    }
    media = MediaFileUpload(video_path, mimetype="video/mp4", resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return f"https://youtube.com/shorts/{resp['id']}"


def publish_facebook(video_path: str, meta: dict) -> str:
    if not FB_PAGE_ID or not FB_PAGE_ACCESS_TOKEN:
        raise ValueError("FB_PAGE_ID or FB_PAGE_ACCESS_TOKEN missing.")
    base = f"https://graph.facebook.com/v21.0/{FB_PAGE_ID}/video_reels"
    init_response = requests.post(base, data={"upload_phase": "start", "access_token": FB_PAGE_ACCESS_TOKEN}, timeout=30)
    init_response.raise_for_status()
    init = init_response.json()
    vid_id = init.get("video_id")
    if not vid_id or not init.get("upload_url"):
        raise RuntimeError(f"FB reel init error: {init}")
    with open(video_path, "rb") as f:
        requests.post(
            init["upload_url"],
            headers={"Authorization": f"OAuth {FB_PAGE_ACCESS_TOKEN}", "offset": "0", "file_size": str(os.path.getsize(video_path))},
            data=f, timeout=180
        ).raise_for_status()
    requests.post(
        base,
        data={"upload_phase": "finish", "video_id": vid_id, "video_state": "PUBLISHED", "description": meta["fb_caption"], "access_token": FB_PAGE_ACCESS_TOKEN},
        timeout=60
    ).raise_for_status()
    return f"https://www.facebook.com/reel/{vid_id}"


def publish_instagram(public_video_url: str, meta: dict) -> str:
    if not IG_USER_ID or not IG_ACCESS_TOKEN:
        raise ValueError("IG_USER_ID or IG_ACCESS_TOKEN missing; Instagram is configured as a required platform.")
    create_res = requests.post(
        f"https://graph.facebook.com/v21.0/{IG_USER_ID}/media",
        data={
            "media_type": "REELS",
            "video_url": public_video_url,
            "caption": meta["ig_caption"],
            "share_to_feed": "true",
            "access_token": IG_ACCESS_TOKEN
        },
        timeout=45
    )
    create_res.raise_for_status()
    create_data = create_res.json()
    if create_data.get("error"):
        raise RuntimeError(f"IG container creation error: {create_data}")
    creation_id = create_data.get("id")
    if not creation_id:
        raise RuntimeError(f"IG container error: {create_res}")

    for _ in range(15):
        time.sleep(5)
        st = requests.get(
            f"https://graph.facebook.com/v21.0/{creation_id}",
            params={"fields": "status_code", "access_token": IG_ACCESS_TOKEN},
            timeout=20
        )
        st.raise_for_status()
        st_data = st.json()
        if st_data.get("error"):
            raise RuntimeError(f"IG processing status error: {st_data}")
        status_code = st_data.get("status_code")
        if status_code == "FINISHED":
            break
        if status_code in {"ERROR", "EXPIRED"}:
            raise RuntimeError(f"IG container processing failed: {st_data}")
    else:
        raise TimeoutError("Instagram Reel processing did not reach FINISHED within the polling window.")

    pub = requests.post(
        f"https://graph.facebook.com/v21.0/{IG_USER_ID}/media_publish",
        data={"creation_id": creation_id, "access_token": IG_ACCESS_TOKEN},
        timeout=45
    )
    pub.raise_for_status()
    pub_data = pub.json()
    if pub_data.get("error"):
        raise RuntimeError(f"IG publish error: {pub_data}")
    media_id = pub_data.get("id")
    if not media_id:
        raise RuntimeError(f"IG publish error: {pub}")
    return f"https://www.instagram.com/reel/{media_id}/"


def notify_telegram(msg: str):
    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        try:
            requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                data={"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"},
                timeout=20
            )
        except Exception:
            pass


def delete_release(release_id: str) -> bool:
    """Delete the source release only after all three configured platforms publish."""
    if not GITHUB_TOKEN or not release_id:
        return False
    response = requests.delete(
        f"https://api.github.com/repos/{GITHUB_REPO}/releases/{release_id}",
        headers={"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"},
        timeout=25,
    )
    return response.status_code in (204, 404)


def parse_utc(s: str):
    if not s:
        return None
    try:
        return datetime.strptime(s.replace(" UTC", "").strip(), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except Exception:
        return None



def main():
    ss = get_spreadsheet()
    ws = ss.worksheet(QUEUE_SHEET)
    hmap = get_header_map(ws)
    required = [
        "Status", "Video URL", "YouTube Status", "Facebook Status", "Instagram Status",
        "Compliance Status", "Compliance Issues"
    ]
    missing = [name for name in required if name not in hmap]
    if missing:
        raise RuntimeError(
            "Publishing stopped safely. Furora_Queue is missing required compliance columns: "
            + ", ".join(missing)
            + ". Update the Google Sheets Apps Script and run setupFuroraSheet() first."
        )

    settings = get_settings(ss)
    daily_limit = min(int(settings.get("daily_publish_limit", 2)), int(settings.get("max_daily_cap", 3)))
    stagger_mins = max(15, int(settings.get("stagger_minutes", 90)))
    now_utc = datetime.now(timezone.utc)
    today_prefix = now_utc.strftime("%Y-%m-%d")
    rows = ws.get_all_values()

    # Count unique episodes that started publishing today, not just fully completed
    # episodes. In-progress episodes may finish their remaining platforms, but a new
    # episode cannot start once the daily episode cap has been reached.
    started_today_rows = set()
    for i, existing in enumerate(rows[1:], start=2):
        stamp = get_val(existing, hmap, "Last Platform Publish At (UTC)")
        daily_stamp = get_val(existing, hmap, "Daily Slot Used")
        if stamp.startswith(today_prefix) or daily_stamp.startswith(today_prefix):
            started_today_rows.add(i)
    started_today = len(started_today_rows)

    # A shared queue-wide cooldown prevents multiple approved episodes from publishing
    # back-to-back. FORCE_ROW/FORCE_PUBLISH intentionally bypasses this cooldown.
    last_activity = None
    if "Last Platform Publish At (UTC)" in hmap:
        for existing in rows[1:]:
            stamp = parse_utc(get_val(existing, hmap, "Last Platform Publish At (UTC)"))
            if stamp and (last_activity is None or stamp > last_activity):
                last_activity = stamp

    for idx in range(1, len(rows)):
        row_num = idx + 1
        r = rows[idx]
        status = get_val(r, hmap, "Status")
        is_forced = status == "FORCE_PUBLISH" or (FORCE_ROW and str(row_num) == FORCE_ROW)

        if not is_forced:
            if status not in {"APPROVED", "SCHEDULED"}:
                continue
            row_already_started_today = row_num in started_today_rows
            if started_today >= daily_limit and not row_already_started_today:
                print(f"Daily episode limit ({daily_limit}) reached; no new episode will start until next UTC day.")
                return
            due = parse_utc(get_val(r, hmap, "Target Publish Slot (UTC)"))
            if due is None or now_utc < due:
                continue
            if last_activity and now_utc < last_activity + timedelta(minutes=stagger_mins):
                next_allowed = last_activity + timedelta(minutes=stagger_mins)
                print(f"Queue cooldown active until {next_allowed:%Y-%m-%d %H:%M UTC}; no episode will publish yet.")
                return

        # Fail-closed gate: FORCE_ROW/FORCE_PUBLISH never bypass compliance.
        compliance_status = get_val(r, hmap, "Compliance Status").strip().upper()
        if compliance_status != "PASS":
            compliance_issues = get_val(r, hmap, "Compliance Issues", "No details recorded.")
            message = (
                f"Compliance Gate blocked row {row_num}: status={compliance_status or 'MISSING'}. "
                f"Issues: {compliance_issues[:500]}"
            )
            print(message)
            update_cells(ws, row_num, hmap, {"Last Error": message[:900]})
            notify_telegram(
                f"⛔ <b>Publishing blocked by Compliance Gate (Row {row_num})</b>\\n"
                f"Compliance Status: {compliance_status or 'MISSING'}\\n"
                f"{compliance_issues[:650]}\\n"
                "Resolve the review items and set Compliance Status to PASS only after verification."
            )
            continue

        video_url = get_val(r, hmap, "Video URL")
        if not video_url.startswith("https://"):
            update_cells(ws, row_num, hmap, {"Last Error": "Video URL is missing or is not HTTPS."})
            continue

        raw_title = get_val(r, hmap, "Shorts Title")
        script_text = get_val(r, hmap, "Voiceover Script")
        topic_text = get_val(r, hmap, "Story Topic")
        mood_text = get_val(r, hmap, "Content Mood")
        disclosure_flag = get_val(r, hmap, "AI Disclosure")
        release_id = get_val(r, hmap, "Release ID")
        disclose_ai = should_disclose_ai(disclosure_flag, topic_text, mood_text)
        meta = generate_platform_metadata(raw_title, script_text, disclose_ai)
        master_file = f"master_fh_{row_num}.mp4"

        try:
            with requests.get(video_url, stream=True, timeout=120) as resp:
                resp.raise_for_status()
                with open(master_file, "wb") as f:
                    for chunk in resp.iter_content(1024 * 1024):
                        if chunk:
                            f.write(chunk)
            if not os.path.exists(master_file) or os.path.getsize(master_file) < 1024:
                raise RuntimeError("Downloaded video is empty or unexpectedly small.")

            yt_st = get_val(r, hmap, "YouTube Status")
            fb_st = get_val(r, hmap, "Facebook Status")
            ig_st = get_val(r, hmap, "Instagram Status")
            next_slot = (now_utc + timedelta(minutes=stagger_mins)).strftime("%Y-%m-%d %H:%M UTC")
            published_any = False

            # Each scheduled run publishes at most one platform, preserving the existing stagger.
            if yt_st != "PUBLISHED":
                variant = f"yt_var_{row_num}.mp4"
                try:
                    create_unique_platform_variant(master_file, "yt", variant)
                    platform_url = publish_youtube(variant, meta, disclose_ai)
                finally:
                    if os.path.exists(variant):
                        os.remove(variant)
                update_cells(ws, row_num, hmap, {
                    "YouTube Status": "PUBLISHED", "YouTube URL": platform_url,
                    "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                    "Target Publish Slot (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC") if is_forced else next_slot,
                    "Last Platform Publish At (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
                    "Last Error": "",
                })
                notify_telegram(f"▶️ <b>YouTube published (Row {row_num})</b>\n{platform_url}")
                published_any = True
                if not is_forced:
                    return

            if fb_st != "PUBLISHED":
                variant = f"fb_var_{row_num}.mp4"
                try:
                    create_unique_platform_variant(master_file, "fb", variant)
                    platform_url = publish_facebook(variant, meta)
                finally:
                    if os.path.exists(variant):
                        os.remove(variant)
                update_cells(ws, row_num, hmap, {
                    "Facebook Status": "PUBLISHED", "Facebook URL": platform_url,
                    "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                    "Target Publish Slot (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC") if is_forced else next_slot,
                    "Last Platform Publish At (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
                    "Last Error": "",
                })
                notify_telegram(f"📘 <b>Facebook Reels published (Row {row_num})</b>\n{platform_url}")
                published_any = True
                if not is_forced:
                    return

            if ig_st != "PUBLISHED":
                platform_url = publish_instagram(video_url, meta)
                update_cells(ws, row_num, hmap, {
                    "Instagram Status": "PUBLISHED", "Instagram URL": platform_url,
                    "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                    "Target Publish Slot (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC") if is_forced else next_slot,
                    "Last Platform Publish At (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
                    "Last Error": "",
                })
                notify_telegram(f"📸 <b>Instagram Reels published (Row {row_num})</b>\n{platform_url}")
                published_any = True
                if not is_forced:
                    return

            # All three configured platforms are published; TikTok is intentionally absent.
            fresh_rows = ws.get_all_values()
            fresh_row = fresh_rows[row_num - 1] if row_num - 1 < len(fresh_rows) else r
            all_done = all(get_val(fresh_row, hmap, col) == "PUBLISHED" for col in ("YouTube Status", "Facebook Status", "Instagram Status"))
            if all_done:
                update_cells(ws, row_num, hmap, {
                    "Status": "PUBLISHED",
                    "Daily Slot Used": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
                    "Last Error": "",
                })
                cleaned = delete_release(release_id)
                update_cells(ws, row_num, hmap, {
                    "Cleanup Status": "DELETED" if cleaned else "RETAINED_RELEASE_DELETE_UNAVAILABLE"
                })
                notify_telegram(
                    f"✅ <b>Furora Haven publishing complete (Row {row_num})</b>\n"
                    "YouTube, Facebook and Instagram are published. TikTok is not part of this workflow."
                )
            return

        except Exception as exc:
            retry_slot = (datetime.now(timezone.utc) + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M UTC")
            update_cells(ws, row_num, hmap, {
                "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                "Target Publish Slot (UTC)": retry_slot,
                "Last Error": f"{type(exc).__name__}: {str(exc)[:850]}",
            })
            notify_telegram(
                f"⚠️ <b>Publishing attempt needs retry (Row {row_num})</b>\n"
                f"{type(exc).__name__}: {str(exc)[:600]}\n"
                "Already-published platform statuses were preserved; the failed step will be retried."
            )
            # Do not fail the whole GitHub Actions run; the next scheduled run retries this row.
            return
        finally:
            if os.path.exists(master_file):
                os.remove(master_file)


if __name__ == "__main__":
    main()

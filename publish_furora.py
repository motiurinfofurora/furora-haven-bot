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
TIKTOK_ACCESS_TOKEN = os.environ.get("TIKTOK_ACCESS_TOKEN")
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
        "tt_title": f"{raw_title[:90]} #FuroraHaven #CuteAnimals #PetsOfTikTok"
    }
    if not GEMINI_API_KEY:
        return fallback

    prompt = (
        "Generate platform-distinct, natural, non-spammy metadata for 'Furora Haven' targeting US, Canada, and Europe.\n"
        f"Title: {raw_title}\nScript: {script_text}\n"
        f"Synthetic/AI disclosure active: {str(disclose_ai).lower()}\n"
        "Avoid repetitive clickbait or excessive hashtags. "
        "Return ONLY valid JSON with keys: yt_title (<=85 chars + #Shorts), yt_desc, yt_tags (list of 8-10 strings), "
        "fb_caption (distinct phrasing + 3-4 hashtags), ig_caption (distinct phrasing + 4-5 hashtags), tt_title (<=100 chars with 3 hashtags)."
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
                "tt_title": str(data.get("tt_title", fallback["tt_title"]))[:140],
            }
        except Exception:
            continue
    return fallback


def create_unique_platform_variant(master_mp4: str, platform_tag: str, out_mp4: str):
    gamma_map = {"yt": "1.00", "fb": "1.01", "ig": "0.99", "tt": "1.01"}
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
    init = requests.post(base, data={"upload_phase": "start", "access_token": FB_PAGE_ACCESS_TOKEN}, timeout=30).json()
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
        return "SKIPPED_NO_IG_CREDS"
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
    ).json()
    creation_id = create_res.get("id")
    if not creation_id:
        raise RuntimeError(f"IG container error: {create_res}")

    for _ in range(15):
        time.sleep(5)
        st = requests.get(
            f"https://graph.facebook.com/v21.0/{creation_id}",
            params={"fields": "status_code", "access_token": IG_ACCESS_TOKEN},
            timeout=20
        ).json().get("status_code")
        if st == "FINISHED":
            break

    pub = requests.post(
        f"https://graph.facebook.com/v21.0/{IG_USER_ID}/media_publish",
        data={"creation_id": creation_id, "access_token": IG_ACCESS_TOKEN},
        timeout=45
    ).json()
    media_id = pub.get("id")
    if not media_id:
        raise RuntimeError(f"IG publish error: {pub}")
    return f"https://www.instagram.com/reel/{media_id}/"


def publish_tiktok(video_path: str, meta: dict, disclose_ai: bool) -> str:
    """Upload a video to TikTok. Missing credentials are a deliberate skip, not success."""
    if not TIKTOK_ACCESS_TOKEN:
        return "SKIPPED_NO_TIKTOK_TOKEN"

    fsize = os.path.getsize(video_path)
    init_response = requests.post(
        "https://open.tiktokapis.com/v2/post/publish/video/init/",
        headers={
            "Authorization": f"Bearer {TIKTOK_ACCESS_TOKEN}",
            "Content-Type": "application/json; charset=UTF-8",
        },
        json={
            "post_info": {
                "title": meta["tt_title"],
                "privacy_level": "PUBLIC_TO_EVERYONE",
                "disable_duet": False,
                "disable_comment": False,
                "disable_stitch": False,
                "is_aigc": bool(disclose_ai),
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": fsize,
                "chunk_size": fsize,
                "total_chunk_count": 1,
            },
        },
        timeout=30,
    )
    init_response.raise_for_status()
    init_res = init_response.json()
    if init_res.get("error", {}).get("code") not in (None, "ok", "OK"):
        raise RuntimeError(f"TikTok init error: {init_res}")

    data = init_res.get("data", {})
    upload_url = data.get("upload_url")
    publish_id = data.get("publish_id", "")
    if not upload_url or not publish_id:
        raise RuntimeError(f"TikTok init response missing upload_url/publish_id: {init_res}")

    with open(video_path, "rb") as vf:
        upload_response = requests.put(
            upload_url,
            headers={
                "Content-Range": f"bytes 0-{fsize - 1}/{fsize}",
                "Content-Type": "video/mp4",
            },
            data=vf,
            timeout=180,
        )
    upload_response.raise_for_status()
    return f"https://www.tiktok.com/@furorahaven (publish_id:{publish_id})"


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
    """Delete the source release only after TikTok has accepted the upload."""
    if not GITHUB_TOKEN or not release_id:
        return False
    response = requests.delete(
        f"https://api.github.com/repos/{GITHUB_REPO}/releases/{release_id}",
        headers={"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"},
        timeout=25,
    )
    return response.status_code in (204, 404)


TERMINAL_SKIP_STATUSES = {"SKIPPED_NO_IG_CREDS", "SKIPPED_NOT_CONFIGURED", "SKIPPED_NO_TIKTOK_TOKEN"}
TIKTOK_CATCHUP_STATUSES = {"SKIPPED_NOT_CONFIGURED", "SKIPPED_NO_TIKTOK_TOKEN", "PENDING_TIKTOK"}


def is_done(status: str) -> bool:
    return status == "PUBLISHED" or status in TERMINAL_SKIP_STATUSES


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
    settings = get_settings(ss)

    daily_limit = min(int(settings.get("daily_publish_limit", 2)), int(settings.get("max_daily_cap", 3)))
    stagger_mins = int(settings.get("stagger_minutes", 90))
    now_utc = datetime.now(timezone.utc)
    today_prefix = now_utc.strftime("%Y-%m-%d")
    rows = ws.get_all_values()

    published_today = sum(
        1 for r in rows[1:]
        if get_val(r, hmap, "Status") == "PUBLISHED"
        and get_val(r, hmap, "Daily Slot Used").startswith(today_prefix)
    )

    # First priority: catch up TikTok for an episode already published elsewhere.
    # This does not consume another daily publishing slot and never republishes other platforms.
    if TIKTOK_ACCESS_TOKEN:
        for idx in range(1, len(rows)):
            row_num = idx + 1
            r = rows[idx]
            if get_val(r, hmap, "Status") != "PUBLISHED":
                continue
            tt_st = get_val(r, hmap, "TikTok Status")
            if tt_st not in TIKTOK_CATCHUP_STATUSES:
                continue
            video_url = get_val(r, hmap, "Video URL")
            if not video_url.startswith("http"):
                update_cells(ws, row_num, hmap, {"TikTok Status": "PENDING_TIKTOK", "Last Error": "TikTok catch-up waiting: Video URL is missing."})
                continue

            master_file = f"master_fh_catchup_{row_num}.mp4"
            variant_file = f"tt_var_catchup_{row_num}.mp4"
            try:
                raw_title = get_val(r, hmap, "Shorts Title")
                script_text = get_val(r, hmap, "Voiceover Script")
                topic_text = get_val(r, hmap, "Story Topic")
                mood_text = get_val(r, hmap, "Content Mood")
                disclosure_flag = get_val(r, hmap, "AI Disclosure")
                release_id = get_val(r, hmap, "Release ID")
                disclose_ai = should_disclose_ai(disclosure_flag, topic_text, mood_text)
                meta = generate_platform_metadata(raw_title, script_text, disclose_ai)

                with requests.get(video_url, stream=True, timeout=120) as resp:
                    resp.raise_for_status()
                    with open(master_file, "wb") as f:
                        for chunk in resp.iter_content(8192):
                            if chunk:
                                f.write(chunk)
                create_unique_platform_variant(master_file, "tt", variant_file)
                tt_url = publish_tiktok(variant_file, meta, disclose_ai)
                if tt_url.startswith("SKIPPED_"):
                    update_cells(ws, row_num, hmap, {"TikTok Status": "SKIPPED_NOT_CONFIGURED", "Cleanup Status": "RETAINED_FOR_TIKTOK"})
                    return

                update_cells(ws, row_num, hmap, {
                    "TikTok Status": "PUBLISHED",
                    "TikTok URL": tt_url,
                    "Cleanup Status": "PENDING_CLEANUP",
                    "Last Error": "",
                })
                cleaned = delete_release(release_id)
                update_cells(ws, row_num, hmap, {"Cleanup Status": "DELETED" if cleaned else "RETAINED_RELEASE_DELETE_UNAVAILABLE"})
                notify_telegram(f"🎵 <b>TikTok catch-up upload accepted (Row {row_num})</b>\n{tt_url}\nYouTube, Facebook and Instagram were not reposted.")
                return
            except Exception as exc:
                update_cells(ws, row_num, hmap, {"TikTok Status": "PENDING_TIKTOK", "Cleanup Status": "RETAINED_FOR_TIKTOK", "Last Error": f"TikTok catch-up: {str(exc)[:500]}"})
                notify_telegram(f"⚠️ <b>TikTok catch-up failed (Row {row_num})</b>\n{str(exc)[:700]}\nThe source release was retained; other platforms were not reposted.")
                return
            finally:
                for path in (master_file, variant_file):
                    if os.path.exists(path):
                        os.remove(path)

    # Normal publishing queue.
    for idx in range(1, len(rows)):
        row_num = idx + 1
        r = rows[idx]
        st = get_val(r, hmap, "Status")
        is_forced = (st == "FORCE_PUBLISH") or (FORCE_ROW and str(row_num) == FORCE_ROW)

        if not is_forced:
            if published_today >= daily_limit:
                print(f"Daily publish limit ({daily_limit}) reached. Locked until next UTC day.")
                return
            if st == "APPROVED":
                pass
            elif st == "SCHEDULED":
                due = parse_utc(get_val(r, hmap, "Target Publish Slot (UTC)"))
                if not due or now_utc < due:
                    continue
            else:
                continue

        video_url = get_val(r, hmap, "Video URL")
        if not video_url.startswith("http"):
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
                    for chunk in resp.iter_content(8192):
                        if chunk:
                            f.write(chunk)

            yt_st = get_val(r, hmap, "YouTube Status")
            fb_st = get_val(r, hmap, "Facebook Status")
            ig_st = get_val(r, hmap, "Instagram Status")
            tt_st = get_val(r, hmap, "TikTok Status")
            next_slot = (now_utc + timedelta(minutes=stagger_mins)).strftime("%Y-%m-%d %H:%M UTC")

            if not is_done(yt_st):
                v_yt = f"yt_var_{row_num}.mp4"
                try:
                    create_unique_platform_variant(master_file, "yt", v_yt)
                    yt_url = publish_youtube(v_yt, meta, disclose_ai)
                finally:
                    if os.path.exists(v_yt):
                        os.remove(v_yt)
                update_cells(ws, row_num, hmap, {
                    "YouTube Status": "PUBLISHED", "YouTube URL": yt_url,
                    "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                    "Target Publish Slot (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC") if is_forced else next_slot,
                    "Last Error": "",
                })
                notify_telegram(f"▶️ <b>YouTube Published (Row {row_num}):</b>\n{yt_url}\nNext platform scheduled in {0 if is_forced else stagger_mins} min.")
                if not is_forced:
                    return

            if not is_done(fb_st):
                v_fb = f"fb_var_{row_num}.mp4"
                try:
                    create_unique_platform_variant(master_file, "fb", v_fb)
                    fb_url = publish_facebook(v_fb, meta)
                finally:
                    if os.path.exists(v_fb):
                        os.remove(v_fb)
                update_cells(ws, row_num, hmap, {
                    "Facebook Status": "PUBLISHED", "Facebook URL": fb_url,
                    "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                    "Target Publish Slot (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC") if is_forced else next_slot,
                    "Last Error": "",
                })
                notify_telegram(f"📘 <b>Facebook Reels Published (Row {row_num}):</b>\n{fb_url}\nNext platform scheduled in {0 if is_forced else stagger_mins} min.")
                if not is_forced:
                    return

            if not is_done(ig_st):
                ig_url = publish_instagram(video_url, meta)
                if ig_url == "SKIPPED_NO_IG_CREDS":
                    update_cells(ws, row_num, hmap, {"Instagram Status": "SKIPPED_NO_IG_CREDS"})
                    notify_telegram(f"ℹ️ <b>Instagram skipped (Row {row_num}):</b> credentials are not configured.")
                else:
                    update_cells(ws, row_num, hmap, {
                        "Instagram Status": "PUBLISHED", "Instagram URL": ig_url,
                        "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                        "Target Publish Slot (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC") if is_forced else next_slot,
                        "Last Error": "",
                    })
                    notify_telegram(f"📸 <b>Instagram Reels Published (Row {row_num}):</b>\n{ig_url}\nNext platform scheduled in {0 if is_forced else stagger_mins} min.")
                    if not is_forced:
                        return

            # TikTok is optional until the account/app is approved and its token is configured.
            if not is_done(tt_st):
                if not TIKTOK_ACCESS_TOKEN:
                    update_cells(ws, row_num, hmap, {
                        "TikTok Status": "SKIPPED_NOT_CONFIGURED",
                        "Cleanup Status": "RETAINED_FOR_TIKTOK",
                        "Status": "PUBLISHED",
                        "Daily Slot Used": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
                        "Last Error": "",
                    })
                    notify_telegram(
                        f"✅ <b>Configured platforms complete (Row {row_num})</b>\n"
                        "YouTube, Facebook and Instagram are complete. TikTok was skipped because its token is not configured.\n"
                        "The source release is retained for TikTok catch-up after approval."
                    )
                    return

                v_tt = f"tt_var_{row_num}.mp4"
                try:
                    create_unique_platform_variant(master_file, "tt", v_tt)
                    tt_url = publish_tiktok(v_tt, meta, disclose_ai)
                finally:
                    if os.path.exists(v_tt):
                        os.remove(v_tt)

                if tt_url.startswith("SKIPPED_"):
                    update_cells(ws, row_num, hmap, {
                        "TikTok Status": "SKIPPED_NOT_CONFIGURED", "Cleanup Status": "RETAINED_FOR_TIKTOK",
                        "Status": "PUBLISHED", "Daily Slot Used": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
                    })
                    notify_telegram(f"ℹ️ <b>TikTok skipped (Row {row_num}).</b> Source release retained for later catch-up.")
                    return

                update_cells(ws, row_num, hmap, {"TikTok Status": "PUBLISHED", "TikTok URL": tt_url, "Cleanup Status": "PENDING_CLEANUP"})
                cleaned = delete_release(release_id)
                update_cells(ws, row_num, hmap, {
                    "Status": "PUBLISHED", "Daily Slot Used": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
                    "Cleanup Status": "DELETED" if cleaned else "RETAINED_RELEASE_DELETE_UNAVAILABLE", "Last Error": "",
                })
                notify_telegram(f"🎵 <b>All configured channels complete (Row {row_num})!</b>\nTikTok upload accepted: {tt_url}")
                return

            # TikTok may already be published, or all configured platforms may have been skipped.
            if is_done(yt_st) and is_done(fb_st) and is_done(ig_st) and is_done(tt_st):
                update_cells(ws, row_num, hmap, {"Status": "PUBLISHED", "Daily Slot Used": now_utc.strftime("%Y-%m-%d %H:%M UTC")})
                return

        except Exception as exc:
            update_cells(ws, row_num, hmap, {"Last Error": str(exc)[:1000]})
            notify_telegram(f"❌ <b>Publishing failed (Row {row_num})</b>\n{str(exc)[:700]}")
            raise
        finally:
            if os.path.exists(master_file):
                os.remove(master_file)


if __name__ == "__main__":
    main()

"""
Furora Haven publisher.
Story Mode retains its fail-closed Compliance Gate. Clip Mode rows may publish
after explicit Telegram operator approval; platform safety and duplicate protection remain active.
"""

import os
import re
import json
import hashlib
import time
import subprocess
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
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
BUFFER_API_KEY = os.environ.get("BUFFER_API_KEY")
BUFFER_TIKTOK_CHANNEL_ID = os.environ.get("BUFFER_TIKTOK_CHANNEL_ID", "6b1d74555ead0a865dab79e9")
BUFFER_API_URL = "https://api.buffer.com"
META_GRAPH_API_VERSION = os.environ.get("META_GRAPH_API_VERSION", "v27.0").strip() or "v27.0"
BUFFER_TIKTOK_DAILY_LIMIT = 3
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
    defaults = {"daily_publish_limit": 3, "max_daily_cap": 3, "stagger_minutes": 90}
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


def ensure_metadata_columns(ws):
    """Add cache columns safely, expanding the sheet grid before writing headers."""
    headers = [str(h).strip() for h in ws.row_values(1)]
    required = (
        "Platform Metadata JSON",
        "Platform Metadata Version",
        "Platform Metadata Source Hash",
        "TikTok Status",
        "TikTok Post ID",
        "TikTok URL",
        "YouTube Submitted At (Asia/Dhaka)",
        "Facebook Submitted At (Asia/Dhaka)",
        "Instagram Submitted At (Asia/Dhaka)",
        "TikTok Submitted At (Asia/Dhaka)",
        "YouTube Video ID",
        "Facebook Video ID",
        "Instagram Container ID",
        "YouTube Publish Started At (UTC)",
        "Facebook Publish Started At (UTC)",
        "Instagram Publish Started At (UTC)",
    )
    missing = [name for name in required if name not in headers]

    if missing:
        # Google Sheets rejects writes beyond gridProperties.columnCount.
        # Expand once for all missing columns, then write the new headers together.
        ws.add_cols(len(missing))
        start_col = len(headers) + 1
        cells = [
            gspread.Cell(row=1, col=start_col + offset, value=name)
            for offset, name in enumerate(missing)
        ]
        ws.update_cells(cells, value_input_option="RAW")

    return {str(h).strip(): i + 1 for i, h in enumerate(ws.row_values(1))}


def dhaka_timestamp() -> str:
    """Return the local operational timestamp; audience scheduling remains UTC."""
    return datetime.now(ZoneInfo("Asia/Dhaka")).strftime("%Y-%m-%d %H:%M:%S %z")


def get_val(row, hmap, col, default=""):
    idx = hmap.get(col, 0) - 1
    return row[idx].strip() if 0 <= idx < len(row) else default


def update_cells(ws, row_num, hmap, updates):
    cells = [gspread.Cell(row=row_num, col=hmap[k], value=str(v)) for k, v in updates.items() if k in hmap]
    if cells:
        ws.update_cells(cells)


def should_disclose_ai(disclosure_flag: str, topic: str, mood: str) -> bool:
    """Respect explicit disclosure flags and common affirmative values."""
    flag = (disclosure_flag or "").strip().upper().replace("-", "_").replace(" ", "_")
    if flag in {"NONE", "OFF", "NO", "FALSE", "ORGANIC", "NOT_REQUIRED"}:
        return False
    if flag in {"YES", "ON", "TRUE", "AI", "SYNTHETIC", "AI_GENERATED", "AI_ASSISTED_DISCLOSE", "AI_ASSISTED", "AI_DISCLOSE", "FORCE_AI", "GENERATED"}:
        return True
    combined = f"{topic} {mood}".lower()
    return (
        any(term in combined for term in ("ai-generated", "ai generated", "synthetic", "veo", "generated scene"))
        or re.search(r"\bgoogle\s+flow\b", combined) is not None
    )


METADATA_VERSION = "us_platform_v5_tiktok_disclosure"


def metadata_source_hash(raw_title: str, script_text: str, topic_text: str, mood_text: str, disclosure_flag: str) -> str:
    """Invalidate cached copy whenever any source field affecting metadata changes."""
    source = {
        "title": (raw_title or "").strip(),
        "script": (script_text or "").strip(),
        "topic": (topic_text or "").strip(),
        "mood": (mood_text or "").strip(),
        "ai_disclosure": (disclosure_flag or "").strip(),
    }
    payload = json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def generate_platform_metadata(raw_title: str, script_text: str, disclose_ai: bool, topic_text: str = ""):
    """Create distinct US-English metadata for each platform, with conservative fallbacks."""
    ai_line = "This is an AI-generated fictional animal story." if disclose_ai else ""
    clean_title = (raw_title or "A Heartwarming Animal Moment").strip()
    short_script = (script_text or "").strip()
    fallback = {
        "yt_title": clean_title[:100],
        "yt_desc": (
            f"{clean_title}.\n\n{short_script[:700]}\n\n"
            "Watch more original animal stories from Furora Haven. Subscribe for heartwarming animal moments.\n"
            + (ai_line + "\n" if ai_line else "")
            + "#Shorts #FuroraHaven #AnimalStories"
        )[:5000],
        "yt_tags": ["Furora Haven", "animal stories", "heartwarming animal story", "cute animals", "animal friendship",
                    "animal shorts", "adorable animals", "feel good videos"],
        "fb_caption": (
            f"{clean_title} 🐾\n\n{short_script[:420]}\n\n"
            "Follow Furora Haven for more animal moments that make your day a little brighter. 💛\n"
            + (ai_line + "\n" if ai_line else "")
            + "#FuroraHaven #AnimalStories #CuteAnimals"
        )[:2200],
        "ig_caption": (
            f"{clean_title} ✨🐾\n\n{short_script[:320]}\n\n"
            "Send this to someone who loves animals. What was your favorite moment? 💛\n"
            + (ai_line + "\n" if ai_line else "")
            + "#FuroraHaven #AnimalReels #AnimalLovers #Heartwarming #CuteAnimals"
        )[:2200],
        "tt_caption": (clean_title[:90].rstrip() + " 🐾\n" + short_script[:220].strip() + "\n" + (ai_line + "\n" if ai_line else "") + "#FuroraHaven #AnimalStories #CuteAnimals #AnimalTok #Heartwarming")[:2200],
    }
    if not GEMINI_API_KEY:
        return fallback

    prompt = (
        "You are the senior social SEO editor for Furora Haven, a family-friendly animal-story brand.\n"
        "AUDIENCE: United States first. Write natural, fluent American English. Do not mention Canada, Europe, Bangladesh, "
        "or claim the video was filmed in the US. Never stuff city/state names or unrelated trending keywords.\n"
        f"Story topic: {topic_text}\nTitle: {clean_title}\nVoiceover/story: {short_script}\n"
        f"AI-generated fictional content disclosure required: {str(disclose_ai).lower()}\n\n"
        "Create THREE genuinely different platform-native versions. All claims must match the story; no invented rescue, "
        "danger, real-world event, animal species, or outcome. No misleading clickbait, engagement bait, or keyword stuffing.\n"
        "YOUTUBE SHORTS: yt_title <= 100 characters, compelling and truthful, put the clearest searchable animal/story phrase "
        "near the beginning; do not append #Shorts to the title. yt_desc: first 2 lines summarize the exact story and include "
        "natural searchable phrases; then a brief Furora Haven subscribe invitation; include #Shorts and 1-2 relevant hashtags. "
        "yt_tags: 8-12 concise relevant search phrases, mixing exact animal/action/topic, animal-story intent, and brand; "
        "no duplicates or unrelated tags.\n"
        "FACEBOOK REELS: fb_caption: strong first-line hook, short conversational story context/payoff, warm natural "
        "Furora Haven follow invitation, one genuine story-specific question; 2-4 relevant hashtags. Not a YouTube description.\n"
        "INSTAGRAM REELS: ig_caption: distinct concise opening hook, searchable animal/topic wording naturally in first line, "
        "short emotional payoff, invite a genuine share or save only if natural, one story-specific question; 3-5 relevant hashtags. "
        "Do not copy the Facebook caption.\n"
        "TIKTOK: tt_caption must be a distinct short, natural American-English caption based on the exact footage/story, include exactly five relevant hashtags, and stay within 2200 characters. "
        "If AI disclosure is required, include the exact sentence 'AI-generated fictional animal story.' before the hashtags.\n"
        "Do not use generic daily-post claims. Keep FB/IG captions readable and concise. If AI disclosure is required, "
        "include the exact plain-language sentence 'AI-generated fictional animal story.' in all platform captions.\n"
        "Return ONLY valid JSON with exact keys yt_title, yt_desc, yt_tags (array), fb_caption, ig_caption, tt_caption."
    )
    for model in GEMINI_MODELS:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
            res = requests.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"responseMimeType": "application/json", "temperature": 0.65}},
                timeout=35
            )
            if res.status_code != 200:
                continue
            parts = res.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
            txt = "".join(p.get("text", "") for p in parts if not p.get("thought")).replace("```json", "").replace("```", "").strip()
            data = json.loads(txt)
            title = str(data.get("yt_title", "")).strip()
            desc = str(data.get("yt_desc", "")).strip()
            fb = str(data.get("fb_caption", "")).strip()
            ig = str(data.get("ig_caption", "")).strip()
            tt = str(data.get("tt_caption", "")).strip()
            tags = data.get("yt_tags", [])
            if not isinstance(tags, list):
                tags = []
            tags = list(dict.fromkeys(str(t).strip() for t in tags if str(t).strip()))[:12]
            if not title or not desc or not fb or not ig or len(tags) < 5:
                continue
            if not tt or len(re.findall(r"(?<!\w)#[A-Za-z0-9_]+", tt)) != 5:
                tt = fallback["tt_caption"]
            if disclose_ai and "ai-generated fictional animal story." not in tt.lower():
                tt_tags = re.findall(r"(?<!\w)#[A-Za-z0-9_]+", tt)
                tt_body = re.sub(r"\s*#[A-Za-z0-9_]+", "", tt).rstrip()
                tt = (tt_body + "\n" + ai_line + "\n" + " ".join(tt_tags)).strip()
            if disclose_ai:
                for key, value in (("yt_desc", desc), ("fb_caption", fb), ("ig_caption", ig)):
                    if "ai-generated fictional animal story." not in value.lower():
                        if key == "yt_desc":
                            desc = value + "\n\n" + ai_line
                        elif key == "fb_caption":
                            fb = value + "\n" + ai_line
                        else:
                            ig = value + "\n" + ai_line
            if "#Shorts" not in desc:
                desc += "\n\n#Shorts"
            return {
                "yt_title": title[:100],
                "yt_desc": desc[:5000],
                "yt_tags": tags,
                "fb_caption": fb[:2200],
                "ig_caption": ig[:2200],
                "tt_caption": tt[:2200],
            }
        except Exception as exc:
            print(f"Metadata generation failed with {model}: {type(exc).__name__}: {str(exc)[:180]}")
            continue
    print("Using deterministic platform metadata fallback.")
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


def platform_needs_manual_review(status: str) -> bool:
    """True when a remote publish may have been accepted and must never be blindly retried."""
    return (status or "").strip().upper() in {"SUBMITTING", "REVIEW", "UNKNOWN", "ERROR", "NEEDS_REVIEW"}


def publish_youtube(video_path: str, meta: dict, disclose_ai: bool, on_video_created=None) -> str:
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
    video_id = str(resp.get("id", "")).strip()
    if not video_id:
        raise RuntimeError("YouTube upload returned no video ID; publishing state requires manual review.")
    if on_video_created:
        on_video_created(video_id)
    return f"https://youtube.com/shorts/{video_id}"


def publish_facebook(video_path: str, meta: dict, disclose_ai: bool = False, on_video_created=None) -> str:
    if not FB_PAGE_ID or not FB_PAGE_ACCESS_TOKEN:
        raise ValueError("FB_PAGE_ID or FB_PAGE_ACCESS_TOKEN missing.")
    base = f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/{FB_PAGE_ID}/video_reels"
    init_response = requests.post(
        base,
        data={
            "upload_phase": "start",
            "is_ai_generated": str(bool(disclose_ai)).lower(),
            "access_token": FB_PAGE_ACCESS_TOKEN,
        },
        timeout=30,
    )
    init_response.raise_for_status()
    init = init_response.json()
    if init.get("error"):
        raise RuntimeError(f"Facebook Reel initialization failed: {init.get('error')}")
    vid_id = str(init.get("video_id", "")).strip()
    upload_url = init.get("upload_url")
    if not vid_id or not upload_url:
        raise RuntimeError("Facebook Reel initialization returned no video_id/upload_url.")
    # Persist the remote ID immediately: if a later request times out, never create
    # another Reel automatically for the same queue row.
    if on_video_created:
        on_video_created(vid_id)
    with open(video_path, "rb") as f:
        upload_response = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {FB_PAGE_ACCESS_TOKEN}",
                "offset": "0",
                "file_size": str(os.path.getsize(video_path)),
                "Content-Type": "application/octet-stream",
            },
            data=f,
            timeout=180,
        )
    upload_response.raise_for_status()
    upload_data = upload_response.json()
    if upload_data.get("error") or upload_data.get("success") is False:
        raise RuntimeError(f"Facebook Reel binary upload failed: {upload_data.get('error') or upload_data}")
    finish_response = requests.post(
        base,
        data={
            "upload_phase": "finish",
            "video_id": vid_id,
            "video_state": "PUBLISHED",
            "description": meta["fb_caption"],
            "is_ai_generated": str(bool(disclose_ai)).lower(),
            "access_token": FB_PAGE_ACCESS_TOKEN,
        },
        timeout=60,
    )
    finish_response.raise_for_status()
    finish_data = finish_response.json()
    if finish_data.get("error") or finish_data.get("success") is False:
        raise RuntimeError(f"Facebook Reel publish failed: {finish_data.get('error') or finish_data}")
    return f"https://www.facebook.com/reel/{vid_id}"


def publish_instagram(public_video_url: str, meta: dict, on_container_created=None) -> str:
    if not IG_USER_ID or not IG_ACCESS_TOKEN:
        raise ValueError("IG_USER_ID or IG_ACCESS_TOKEN missing; Instagram is configured as a required platform.")
    create_res = requests.post(
        f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/{IG_USER_ID}/media",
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
    creation_id = str(create_data.get("id", "")).strip()
    if not creation_id:
        raise RuntimeError("Instagram container creation returned no container ID.")
    if on_container_created:
        on_container_created(creation_id)

    for _ in range(15):
        time.sleep(5)
        st = requests.get(
            f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/{creation_id}",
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
        f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/{IG_USER_ID}/media_publish",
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



def buffer_graphql(query: str, operation: str, variables: dict = None) -> dict:
    """Call Buffer GraphQL and fail closed on HTTP, GraphQL, or typed mutation errors."""
    if not BUFFER_API_KEY:
        raise RuntimeError("BUFFER_API_KEY is missing; TikTok publishing is safely paused.")
    response = requests.post(
        BUFFER_API_URL,
        headers={"Authorization": f"Bearer {BUFFER_API_KEY}", "Content-Type": "application/json"},
        json={"query": query, **({"variables": variables} if variables else {})},
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("errors"):
        messages = "; ".join(str(e.get("message", "GraphQL error")) for e in payload["errors"])
        raise RuntimeError(f"Buffer {operation} GraphQL error: {messages[:700]}")
    data = payload.get("data") or {}
    result = data.get(operation)
    if not isinstance(result, dict):
        raise RuntimeError(f"Buffer {operation} returned an unexpected response.")
    if result.get("__typename") != "PostActionSuccess" and operation == "createPost":
        raise RuntimeError(f"Buffer rejected TikTok post: {str(result.get('message', result))[:700]}")
    return result


def buffer_create_tiktok_post(video_url: str, caption: str, disclose_ai: bool) -> dict:
    """Import the public release video into Buffer and queue it for automatic TikTok publishing."""
    variables = {
        "input": {
            "channelId": BUFFER_TIKTOK_CHANNEL_ID,
            "text": caption[:150],
            "assets": [{"video": {"url": video_url}}],
            "mode": "addToQueue",
            "schedulingType": "automatic",
            "metadata": {"tiktok": {
                "isAiGenerated": bool(disclose_ai),
                "isBrandOrganic": False,
                "isBrandedContent": False,
            }},
        }
    }
    query = """
    mutation CreateFuroraTikTokPost($input: CreatePostInput!) {
      createPost(input: $input) {
        __typename
        ... on PostActionSuccess {
          post { id status dueAt }
        }
        ... on MutationError { message }
      }
    }
    """
    result = buffer_graphql(query, "createPost", variables)
    post = result.get("post") or {}
    if not post.get("id"):
        raise RuntimeError("Buffer accepted the request but did not return a TikTok Post ID.")
    return post


def buffer_get_tiktok_post(post_id: str) -> dict:
    """Read the authoritative Buffer publishing status for a previously queued post."""
    safe_id = json.dumps(post_id)
    query = f"""
    query FuroraTikTokPostStatus {{
      post(input: {{ id: {safe_id} }}) {{
        id status externalLink error {{ message }}
      }}
    }}
    """
    response = requests.post(
        BUFFER_API_URL,
        headers={"Authorization": f"Bearer {BUFFER_API_KEY}", "Content-Type": "application/json"},
        json={"query": query},
        timeout=45,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("errors"):
        messages = "; ".join(str(e.get("message", "GraphQL error")) for e in payload["errors"])
        raise RuntimeError(f"Buffer TikTok status query failed: {messages[:700]}")
    post = (payload.get("data") or {}).get("post")
    if not isinstance(post, dict) or not post.get("id"):
        raise RuntimeError("Buffer did not return the saved TikTok post; keeping the Release and Post ID.")
    return post


def tiktok_submissions_today(rows: list, hmap: dict, now_local: datetime) -> int:
    """Count TikTok submissions created on the current Asia/Dhaka calendar day."""
    day = now_local.strftime("%Y-%m-%d")
    count = 0
    for existing in rows[1:]:
        stamp = get_val(existing, hmap, "TikTok Submitted At (Asia/Dhaka)")
        if stamp.startswith(day) and get_val(existing, hmap, "TikTok Post ID"):
            count += 1
    return count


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
    """Delete the source release only after YouTube, Facebook, Instagram, and TikTok are confirmed published."""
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
    hmap = ensure_metadata_columns(ws)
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

    # Cooldown is enforced per episode through each row's Target Publish Slot.
    # A queue-wide cooldown would let a pending TikTok post block unrelated episodes.
    for idx in range(1, len(rows)):
        row_num = idx + 1
        r = rows[idx]
        status = get_val(r, hmap, "Status")
        is_forced = status == "FORCE_PUBLISH" or (FORCE_ROW and str(row_num) == FORCE_ROW)

        if status not in {"APPROVED", "SCHEDULED", "FORCE_PUBLISH"} and not (FORCE_ROW and str(row_num) == FORCE_ROW):
            continue
        row_already_started_today = row_num in started_today_rows
        if started_today >= daily_limit and not row_already_started_today:
            print(f"Daily episode limit ({daily_limit}) reached; no new episode will start until next UTC day.")
            if is_forced:
                update_cells(ws, row_num, hmap, {
                    "Status": "SCHEDULED",
                    "Last Error": f"Daily publishing limit ({daily_limit}) reached; deferred to its next scheduled slot."
                })
            return
        due = parse_utc(get_val(r, hmap, "Target Publish Slot (UTC)"))
        if not is_forced and (due is None or now_utc < due):
            continue
        # Clip Mode has a distinct, explicit Telegram approval action. Do not
        # require a second manual PASS field for those approved FH_CLIP_ rows.
        story_id = get_val(r, hmap, "Story ID")
        approval_status = get_val(r, hmap, "Approval Status").strip().upper()
        is_approved_clip = story_id.startswith("FH_CLIP_") and approval_status == "APPROVED"
        compliance_status = get_val(r, hmap, "Compliance Status").strip().upper()
        if compliance_status != "PASS":
            if not is_approved_clip:
                compliance_issues = get_val(r, hmap, "Compliance Issues", "No details recorded.")
                message = (
                    f"Compliance Gate blocked row {row_num}: status={compliance_status or 'MISSING'}. "
                    f"Issues: {compliance_issues[:500]}"
                )
                print(message)
                update_cells(ws, row_num, hmap, {"Last Error": message[:900]})
                notify_telegram(
                    f"⛔ <b>Publishing blocked by Compliance Gate (Row {row_num})</b>\n"
                    f"Compliance Status: {compliance_status or 'MISSING'}\n"
                    f"{compliance_issues[:650]}\n"
                    "Resolve the review items and set Compliance Status to PASS only after verification."
                )
                continue

        preflight_states = [
            ("YouTube", get_val(r, hmap, "YouTube Status")),
            ("Facebook", get_val(r, hmap, "Facebook Status")),
            ("Instagram", get_val(r, hmap, "Instagram Status")),
        ]
        review_platforms = [name for name, value in preflight_states if platform_needs_manual_review(value)]
        if review_platforms:
            detail = "Manual review required before retry: " + ", ".join(review_platforms)
            update_cells(ws, row_num, hmap, {"Status": "NEEDS_REVIEW", "Last Error": detail})
            print(f"Row {row_num}: {detail}; no automatic re-upload will be attempted.")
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

        master_file = f"master_fh_{row_num}.mp4"
        remote_submission_started = set()

        try:
            # Reuse metadata only when both its schema version and source fingerprint match.
            source_hash = metadata_source_hash(raw_title, script_text, topic_text, mood_text, disclosure_flag)
            cached_meta_json = get_val(r, hmap, "Platform Metadata JSON")
            cached_meta_version = get_val(r, hmap, "Platform Metadata Version")
            cached_source_hash = get_val(r, hmap, "Platform Metadata Source Hash")
            meta = None
            if cached_meta_json and cached_meta_version == METADATA_VERSION and cached_source_hash == source_hash:
                try:
                    candidate = json.loads(cached_meta_json)
                    required_meta = {"yt_title", "yt_desc", "yt_tags", "fb_caption", "ig_caption", "tt_caption"}
                    valid_text = all(isinstance(candidate.get(key), str) and candidate[key].strip()
                                     for key in ("yt_title", "yt_desc", "fb_caption", "ig_caption"))
                    valid_tags = isinstance(candidate.get("yt_tags"), list) and 5 <= len(candidate["yt_tags"]) <= 12
                    if required_meta.issubset(candidate) and valid_text and valid_tags:
                        meta = candidate
                except (TypeError, ValueError):
                    meta = None
            if meta is None:
                meta = generate_platform_metadata(raw_title, script_text, disclose_ai, topic_text)
                update_cells(ws, row_num, hmap, {
                    "Platform Metadata JSON": json.dumps(meta, ensure_ascii=False, separators=(",", ":")),
                    "Platform Metadata Version": METADATA_VERSION,
                    "Platform Metadata Source Hash": source_hash,
                })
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
                    update_cells(ws, row_num, hmap, {
                        "YouTube Status": "SUBMITTING",
                        "YouTube Publish Started At (UTC)": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                    })
                    remote_submission_started.add("YouTube")
                    platform_url = publish_youtube(
                        variant, meta, disclose_ai,
                        on_video_created=lambda video_id: update_cells(ws, row_num, hmap, {"YouTube Video ID": video_id}),
                    )
                finally:
                    if os.path.exists(variant):
                        os.remove(variant)
                update_cells(ws, row_num, hmap, {
                    "YouTube Status": "PUBLISHED", "YouTube URL": platform_url,
                    "YouTube Submitted At (Asia/Dhaka)": dhaka_timestamp(),
                    "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                    "Target Publish Slot (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC") if is_forced else next_slot,
                    "Last Platform Publish At (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
                    "Last Error": "",
                })
                remote_submission_started.discard("YouTube")
                notify_telegram(f"▶️ <b>YouTube published (Row {row_num})</b>\n{platform_url}")
                published_any = True
                if not is_forced:
                    return

            if fb_st != "PUBLISHED":
                variant = f"fb_var_{row_num}.mp4"
                try:
                    create_unique_platform_variant(master_file, "fb", variant)
                    update_cells(ws, row_num, hmap, {
                        "Facebook Status": "SUBMITTING",
                        "Facebook Publish Started At (UTC)": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                    })
                    remote_submission_started.add("Facebook")
                    platform_url = publish_facebook(
                        variant, meta, disclose_ai,
                        on_video_created=lambda video_id: update_cells(ws, row_num, hmap, {"Facebook Video ID": video_id}),
                    )
                finally:
                    if os.path.exists(variant):
                        os.remove(variant)
                update_cells(ws, row_num, hmap, {
                    "Facebook Status": "PUBLISHED", "Facebook URL": platform_url,
                    "Facebook Submitted At (Asia/Dhaka)": dhaka_timestamp(),
                    "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                    "Target Publish Slot (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC") if is_forced else next_slot,
                    "Last Platform Publish At (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
                    "Last Error": "",
                })
                remote_submission_started.discard("Facebook")
                notify_telegram(f"📘 <b>Facebook Reels published (Row {row_num})</b>\n{platform_url}")
                published_any = True
                if not is_forced:
                    return

            if ig_st != "PUBLISHED":
                update_cells(ws, row_num, hmap, {
                    "Instagram Status": "SUBMITTING",
                    "Instagram Publish Started At (UTC)": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                })
                remote_submission_started.add("Instagram")
                platform_url = publish_instagram(
                    video_url, meta,
                    on_container_created=lambda container_id: update_cells(ws, row_num, hmap, {"Instagram Container ID": container_id}),
                )
                update_cells(ws, row_num, hmap, {
                    "Instagram Status": "PUBLISHED", "Instagram URL": platform_url,
                    "Instagram Submitted At (Asia/Dhaka)": dhaka_timestamp(),
                    "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                    "Target Publish Slot (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC") if is_forced else next_slot,
                    "Last Platform Publish At (UTC)": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
                    "Last Error": "",
                })
                remote_submission_started.discard("Instagram")
                notify_telegram(f"📸 <b>Instagram Reels published (Row {row_num})</b>\n{platform_url}")
                published_any = True
                if not is_forced:
                    return

            # TikTok is strictly last: the three direct publishers must be PUBLISHED first.
            fresh_rows = ws.get_all_values()
            fresh_row = fresh_rows[row_num - 1] if row_num - 1 < len(fresh_rows) else r
            prior_three_done = all(
                get_val(fresh_row, hmap, col) == "PUBLISHED"
                for col in ("YouTube Status", "Facebook Status", "Instagram Status")
            )
            if not prior_three_done:
                print(f"Row {row_num}: TikTok prerequisites are not all published; skipping this row without blocking later rows.")
                continue

            tt_status = get_val(fresh_row, hmap, "TikTok Status").upper()
            tt_post_id = get_val(fresh_row, hmap, "TikTok Post ID")
            tt_url = get_val(fresh_row, hmap, "TikTok URL")

            # If a Buffer post already exists, poll it. Never create a second post
            # merely because a status lookup failed or Buffer is still processing.
            if tt_post_id:
                tt_post = buffer_get_tiktok_post(tt_post_id)
                buffer_status = str(tt_post.get("status", "")).lower()
                if buffer_status == "sent":
                    tt_url = tt_post.get("externalLink") or tt_url
                    update_cells(ws, row_num, hmap, {
                        "TikTok Status": "PUBLISHED",
                        "TikTok URL": tt_url,
                        "Last Error": "",
                    })
                    notify_telegram(
                        f"🎵 <b>TikTok published via Buffer (Row {row_num})</b>\n"
                        + (tt_url or "Buffer confirmed status: sent")
                    )
                elif buffer_status == "error":
                    err_obj = tt_post.get("error") or {}
                    detail = str(err_obj.get("message") or "Buffer reports TikTok publishing error.")
                    update_cells(ws, row_num, hmap, {
                        "TikTok Status": "ERROR",
                        "Last Error": ("TikTok Buffer error: " + detail)[:900],
                    })
                    notify_telegram(
                        f"⚠️ <b>TikTok needs manual review (Row {row_num})</b>\n"
                        f"{detail[:600]}\nRelease and Buffer Post ID were retained; no duplicate retry was created."
                    )
                    continue
                else:
                    update_cells(ws, row_num, hmap, {"TikTok Status": "QUEUED"})
                    print(f"TikTok Buffer post {tt_post_id} is still {buffer_status or 'pending'}; moving to the next queue row.")
                    continue
            else:
                if tt_status in {"ERROR", "SUBMITTING"}:
                    print(f"TikTok is in {tt_status} state; manual review is required before any retry. Skipping this row so other episodes can proceed.")
                    continue
                now_dhaka = datetime.now(ZoneInfo("Asia/Dhaka"))
                submitted_today = tiktok_submissions_today(rows, hmap, now_dhaka)
                if submitted_today >= BUFFER_TIKTOK_DAILY_LIMIT:
                    message = f"TikTok daily submission cap ({BUFFER_TIKTOK_DAILY_LIMIT}) reached for {now_dhaka:%Y-%m-%d} Asia/Dhaka."
                    update_cells(ws, row_num, hmap, {"Last Error": message})
                    notify_telegram(f"⏸️ <b>{message}</b>\nRow {row_num} remains queued; no TikTok post was created. Other eligible rows will still be checked.")
                    continue
                if not BUFFER_API_KEY:
                    raise RuntimeError("BUFFER_API_KEY is missing; TikTok publishing is safely paused.")
                # Persist intent before the remote mutation. If the request times out
                # after Buffer accepts it, a later run must not create a duplicate.
                update_cells(ws, row_num, hmap, {"TikTok Status": "SUBMITTING"})
                tt_post = buffer_create_tiktok_post(video_url, meta["tt_caption"], disclose_ai)
                tt_post_id = tt_post["id"]
                submitted_at = datetime.now(ZoneInfo("Asia/Dhaka")).strftime("%Y-%m-%d %H:%M:%S %z")
                update_cells(ws, row_num, hmap, {
                    "TikTok Status": "QUEUED",
                    "TikTok Post ID": tt_post_id,
                    "TikTok Submitted At (Asia/Dhaka)": submitted_at,
                    "Last Error": "",
                    "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                    "Target Publish Slot (UTC)": (now_utc + timedelta(minutes=stagger_mins)).strftime("%Y-%m-%d %H:%M UTC"),
                })
                notify_telegram(
                    f"📥 <b>TikTok added to Buffer queue (Row {row_num})</b>\n"
                    f"Post ID: <code>{tt_post_id}</code>\n"
                    "এটি এখনো TikTok-এ প্রকাশিত হয়েছে বলে গণ্য নয়; Buffer-এর sent status যাচাই চলবে।"
                )
                return

            # Only four confirmed PUBLISHED statuses permit source Release deletion.
            fresh_rows = ws.get_all_values()
            fresh_row = fresh_rows[row_num - 1] if row_num - 1 < len(fresh_rows) else fresh_row
            all_done = all(
                get_val(fresh_row, hmap, col) == "PUBLISHED"
                for col in ("YouTube Status", "Facebook Status", "Instagram Status", "TikTok Status")
            )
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
                    "YouTube, Facebook, Instagram and TikTok are confirmed published. Source Release cleanup attempted."
                )
            return

        except Exception as exc:
            error_text = f"{type(exc).__name__}: {str(exc)[:850]}"
            try:
                latest_rows = ws.get_all_values()
                latest_row = latest_rows[row_num - 1] if row_num - 1 < len(latest_rows) else r
            except Exception:
                latest_row = r
            uncertain_platforms = sorted(remote_submission_started | {
                name for name, col in (
                    ("YouTube", "YouTube Status"),
                    ("Facebook", "Facebook Status"),
                    ("Instagram", "Instagram Status"),
                )
                if platform_needs_manual_review(get_val(latest_row, hmap, col))
            })
            if uncertain_platforms:
                detail = (
                    "REMOTE_PUBLISH_OUTCOME_UNCERTAIN; manual verification required for "
                    + ", ".join(uncertain_platforms)
                    + ". Automatic retry blocked to prevent duplicate publishing. "
                    + error_text
                )
                update_cells(ws, row_num, hmap, {"Status": "NEEDS_REVIEW", "Last Error": detail[:900]})
                notify_telegram(
                    f"🛑 <b>Furora Haven needs manual publish review (Row {row_num})</b>\n"
                    f"{html.escape(', '.join(uncertain_platforms))}\n"
                    "A platform request may already have been accepted. No automatic retry was scheduled; check the saved platform ID/status before resetting the row."
                )
            else:
                retry_slot = (datetime.now(timezone.utc) + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M UTC")
                update_cells(ws, row_num, hmap, {
                    "Status": "FORCE_PUBLISH" if is_forced else "SCHEDULED",
                    "Target Publish Slot (UTC)": retry_slot,
                    "Last Error": error_text,
                })
                notify_telegram(
                    f"⚠️ <b>Publishing attempt needs retry (Row {row_num})</b>\n"
                    f"{html.escape(error_text[:600])}\n"
                    "No remote platform submission was left in an uncertain state; already-published statuses were preserved."
                )
            # Isolate row failures: the next scheduled run retries this row,
            # while later eligible rows can still publish in this run.
            continue
        finally:
            if os.path.exists(master_file):
                os.remove(master_file)


if __name__ == "__main__":
    main()

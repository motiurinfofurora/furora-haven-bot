import os
import json
from datetime import datetime, timezone
import requests
import gspread
from google.oauth2.service_account import Credentials

SHEET_ID = os.environ.get("SHEET_ID")
GOOGLE_CREDS_JSON = os.environ.get("GOOGLE_CREDENTIALS")
FB_PAGE_ID = os.environ.get("FB_PAGE_ID")
FB_PAGE_ACCESS_TOKEN = os.environ.get("FB_PAGE_ACCESS_TOKEN")
IG_USER_ID = os.environ.get("IG_USER_ID")
IG_ACCESS_TOKEN = os.environ.get("IG_ACCESS_TOKEN") or FB_PAGE_ACCESS_TOKEN
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

ANALYTICS_SHEET = "Furora_Analytics"
GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.1-flash-lite"]


def get_spreadsheet():
    creds = ServiceCredentials.from_service_account_info(
        json.loads(GOOGLE_CREDS_JSON),
        scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    )
    return gspread.authorize(creds).open_by_key(SHEET_ID)


def send_telegram(text: str):
    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        try:
            requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                data={"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML"},
                timeout=20
            )
        except Exception:
            pass


def draft_human_reply(platform: str, comment_text: str) -> dict:
    if not GEMINI_API_KEY:
        return {"should_reply": True, "reply": "Thank you so much for watching and sharing the love! 🐾💛"}

    prompt = (
        "You manage 'Furora Haven' social media accounts (animal moments, heartwarming & fun pet videos).\n"
        f"Platform: {platform}\nIncoming Comment: {comment_text}\n\n"
        "Decide if this comment is safe and friendly to reply to (ignore spam, links, hate, or sensitive topics).\n"
        "If safe, write a warm, short, natural human-like reply (1 sentence, max 18 words, genuine tone, no robotic templates).\n"
        'Return ONLY valid JSON: {"should_reply": true/false, "reply": "..."}'
    )
    for model in GEMINI_MODELS:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
            res = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=20)
            if res.status_code != 200:
                continue
            txt = res.json()["candidates"][0]["content"]["parts"][0]["text"].replace("```json", "").replace("```", "").strip()
            return json.loads(txt)
        except Exception:
            continue
    return {"should_reply": True, "reply": "So glad this brought a smile to your day! 🐾"}


def process_facebook_comments(analytics_ws):
    if not FB_PAGE_ID or not FB_PAGE_ACCESS_TOKEN:
        return
    posts = requests.get(
        f"https://graph.facebook.com/v21.0/{FB_PAGE_ID}/posts",
        params={"fields": "id,message,comments.limit(5){id,message,from,can_reply_privately}", "limit": 5, "access_token": FB_PAGE_ACCESS_TOKEN},
        timeout=25
    ).json().get("data", [])

    existing_notes = "\n".join(analytics_ws.col_values(8)[-40:])

    for post in posts:
        for c in post.get("comments", {}).get("data", []):
            cid = c.get("id", "")
            msg = c.get("message", "").strip()
            author = c.get("from", {}).get("name", "Viewer")
            if not msg or cid in existing_notes or author == "Furora Haven":
                continue

            decision = draft_human_reply("Facebook", msg)
            status = "SKIPPED_SAFE"
            reply_txt = ""
            if decision.get("should_reply") and decision.get("reply"):
                reply_txt = decision["reply"].strip()
                r = requests.post(
                    f"https://graph.facebook.com/v21.0/{cid}/comments",
                    data={"message": reply_txt, "access_token": FB_PAGE_ACCESS_TOKEN},
                    timeout=20
                )
                status = "REPLIED" if r.status_code == 200 else "FAILED"

            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            analytics_ws.append_row([
                now_str, "Facebook", cid, "emotional_and_fun_action",
                "Active Engagement", "Comment Tracked", "14:00-22:30 UTC",
                f"[{cid}] {author}: {msg}", status, f"Reply: {reply_txt}"
            ])
            send_telegram(
                f"💬 <b>New Facebook Comment (Furora Haven)</b>\n"
                f"👤 <b>From:</b> {author}\n"
                f"🗨️ <b>Comment:</b> {msg}\n"
                f"🤖 <b>Action ({status}):</b> {reply_txt or 'Held for manual review'}"
            )


def process_instagram_comments(analytics_ws):
    if not IG_USER_ID or not IG_ACCESS_TOKEN:
        return
    media_list = requests.get(
        f"https://graph.facebook.com/v21.0/{IG_USER_ID}/media",
        params={"fields": "id,caption,comments.limit(5){id,text,username}", "limit": 5, "access_token": IG_ACCESS_TOKEN},
        timeout=25
    ).json().get("data", [])

    existing_notes = "\n".join(analytics_ws.col_values(8)[-40:])

    for m in media_list:
        for c in m.get("comments", {}).get("data", []):
            cid = c.get("id", "")
            msg = c.get("text", "").strip()
            user = c.get("username", "user")
            if not msg or cid in existing_notes or user == "furora.haven":
                continue

            decision = draft_human_reply("Instagram", msg)
            status = "SKIPPED_SAFE"
            reply_txt = ""
            if decision.get("should_reply") and decision.get("reply"):
                reply_txt = decision["reply"].strip()
                r = requests.post(
                    f"https://graph.facebook.com/v21.0/{cid}/replies",
                    data={"message": reply_txt, "access_token": IG_ACCESS_TOKEN},
                    timeout=20
                )
                status = "REPLIED" if r.status_code == 200 else "FAILED"

            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            analytics_ws.append_row([
                now_str, "Instagram", cid, "emotional_and_fun_action",
                "Active Engagement", "Comment Tracked", "14:00-22:30 UTC",
                f"[{cid}] @{user}: {msg}", status, f"Reply: {reply_txt}"
            ])
            send_telegram(
                f"📸 <b>New Instagram Comment (Furora Haven)</b>\n"
                f"👤 <b>From:</b> @{user}\n"
                f"🗨️ <b>Comment:</b> {msg}\n"
                f"🤖 <b>Action ({status}):</b> {reply_txt or 'Held for manual review'}"
            )


def main():
    ss = get_spreadsheet()
    analytics_ws = ss.worksheet(ANALYTICS_SHEET)
    process_facebook_comments(analytics_ws)
    process_instagram_comments(analytics_ws)
    print("Engagement & analytics check completed.")


if __name__ == "__main__":
    main()

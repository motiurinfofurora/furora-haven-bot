import os
import json
import html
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
META_GRAPH_API_VERSION = os.environ.get("META_GRAPH_API_VERSION", "v27.0").strip() or "v27.0"
GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.1-flash-lite"]
GEMINI_FAILURE_NOTIFIED = False


def get_spreadsheet():
    if not GOOGLE_CREDS_JSON or not SHEET_ID:
        raise RuntimeError("GOOGLE_CREDENTIALS or SHEET_ID is missing.")
    creds = Credentials.from_service_account_info(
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
        "You manage 'Furora Haven' social media accounts (heartwarming & fun animal moments for US, Canada, and Europe).\n"
        f"Platform: {platform}\nIncoming Comment: {comment_text}\n\n"
        "Decide if this comment is safe and friendly to reply to (ignore spam, links, hate, or sensitive topics).\n"
        "If safe, write a warm, short, natural human-like reply (1 sentence, max 18 words, genuine tone, no robotic templates).\n"
        'Return ONLY valid JSON: {"should_reply": true/false, "reply": "..."}'
    )
    errors = []
    for model in GEMINI_MODELS:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
            res = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=20)
            if res.status_code != 200:
                errors.append(f"{model}: HTTP {res.status_code} {res.text[:180]}")
                continue
            parts = res.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
            txt = "".join(p.get("text", "") for p in parts if not p.get("thought")).replace("```json", "").replace("```", "").strip()
            parsed = json.loads(txt)
            if isinstance(parsed, dict):
                return {
                    "should_reply": bool(parsed.get("should_reply", True)),
                    "reply": str(parsed.get("reply", "")).strip()
                }
            errors.append(f"{model}: response was not a JSON object")
        except Exception as exc:
            errors.append(f"{model}: {type(exc).__name__}: {str(exc)[:180]}")
    global GEMINI_FAILURE_NOTIFIED
    if errors and not GEMINI_FAILURE_NOTIFIED:
        GEMINI_FAILURE_NOTIFIED = True
        send_telegram("⚠️ <b>Furora Haven Gemini reply assistant</b>\nAll configured Gemini models failed; using the safe fallback reply for now.\n" +
                      html.escape(" | ".join(errors)[:900]))
    return {"should_reply": True, "reply": "So glad this brought a smile to your day! 🐾"}


def process_facebook_comments(analytics_ws):
    if not FB_PAGE_ID or not FB_PAGE_ACCESS_TOKEN:
        return
    try:
        resp = requests.get(
            f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/{FB_PAGE_ID}/posts",
            params={"fields": "id,message,comments.limit(5){id,message,from}", "limit": 5, "access_token": FB_PAGE_ACCESS_TOKEN},
            timeout=25
        )
        if resp.status_code != 200:
            detail = f"Facebook posts API HTTP {resp.status_code}: {resp.text[:300]}"
            print(detail)
            send_telegram("⚠️ <b>Furora Haven Facebook engagement error</b>\n" + html.escape(detail))
            return
        posts = resp.json().get("data", [])
    except Exception as e:
        print(f"FB engagement error: {e}")
        send_telegram("⚠️ <b>Furora Haven Facebook engagement error</b>\n" + html.escape(f"{type(e).__name__}: {e}"))
        return

    existing_notes = "\n".join(analytics_ws.col_values(8)[-60:])

    for post in posts:
        for c in post.get("comments", {}).get("data", []):
            cid = str(c.get("id", "")).strip()
            msg = str(c.get("message", "")).strip()
            author = str((c.get("from") or {}).get("name", "Viewer")).strip()
            if not cid or not msg or f"[{cid}]" in existing_notes or author.lower() == "furora haven":
                continue

            decision = draft_human_reply("Facebook", msg)
            status = "SKIPPED_SAFE"
            reply_txt = ""
            if decision.get("should_reply") and decision.get("reply"):
                reply_txt = decision["reply"]
                try:
                    r = requests.post(
                        f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/{cid}/comments",
                        data={"message": reply_txt, "access_token": FB_PAGE_ACCESS_TOKEN},
                        timeout=20
                    )
                    status = "REPLIED" if r.status_code == 200 else "FAILED"
                except Exception:
                    status = "FAILED"

            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            analytics_ws.append_row([
                now_str, "Facebook", cid, "emotional_and_fun_action",
                "Active Engagement", "Comment Tracked", "14:00-22:30 UTC",
                f"[{cid}] {author}: {msg}", status, f"Reply: {reply_txt}"
            ])
            existing_notes += f"\n[{cid}]"
            send_telegram(
                f"💬 <b>New Facebook Comment (Furora Haven)</b>\n"
                f"👤 <b>From:</b> {html.escape(author)}\n"
                f"🗨️ <b>Comment:</b> {html.escape(msg)}\n"
                f"🤖 <b>Action ({html.escape(status)}):</b> {html.escape(reply_txt or 'Held for manual review')}"
            )


def process_instagram_comments(analytics_ws):
    if not IG_USER_ID or not IG_ACCESS_TOKEN:
        return
    try:
        resp = requests.get(
            f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/{IG_USER_ID}/media",
            params={"fields": "id,caption,comments.limit(5){id,text,username}", "limit": 5, "access_token": IG_ACCESS_TOKEN},
            timeout=25
        )
        if resp.status_code != 200:
            detail = f"Instagram media API HTTP {resp.status_code}: {resp.text[:300]}"
            print(detail)
            send_telegram("⚠️ <b>Furora Haven Instagram engagement error</b>\n" + html.escape(detail))
            return
        media_list = resp.json().get("data", [])
    except Exception as e:
        print(f"IG engagement error: {e}")
        send_telegram("⚠️ <b>Furora Haven Instagram engagement error</b>\n" + html.escape(f"{type(e).__name__}: {e}"))
        return

    existing_notes = "\n".join(analytics_ws.col_values(8)[-60:])

    for m in media_list:
        for c in m.get("comments", {}).get("data", []):
            cid = str(c.get("id", "")).strip()
            msg = str(c.get("text", "")).strip()
            user = str(c.get("username", "user")).strip()
            if not cid or not msg or f"[{cid}]" in existing_notes or user.lower() == "furora.haven":
                continue

            decision = draft_human_reply("Instagram", msg)
            status = "SKIPPED_SAFE"
            reply_txt = ""
            if decision.get("should_reply") and decision.get("reply"):
                reply_txt = decision["reply"]
                try:
                    r = requests.post(
                        f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/{cid}/replies",
                        data={"message": reply_txt, "access_token": IG_ACCESS_TOKEN},
                        timeout=20
                    )
                    status = "REPLIED" if r.status_code == 200 else "FAILED"
                except Exception:
                    status = "FAILED"

            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            analytics_ws.append_row([
                now_str, "Instagram", cid, "emotional_and_fun_action",
                "Active Engagement", "Comment Tracked", "14:00-22:30 UTC",
                f"[{cid}] @{user}: {msg}", status, f"Reply: {reply_txt}"
            ])
            existing_notes += f"\n[{cid}]"
            send_telegram(
                f"📸 <b>New Instagram Comment (Furora Haven)</b>\n"
                f"👤 <b>From:</b> @{html.escape(user)}\n"
                f"🗨️ <b>Comment:</b> {html.escape(msg)}\n"
                f"🤖 <b>Action ({html.escape(status)}):</b> {html.escape(reply_txt or 'Held for manual review')}"
            )


def main():
    ss = get_spreadsheet()
    analytics_ws = ss.worksheet(ANALYTICS_SHEET)
    process_facebook_comments(analytics_ws)
    process_instagram_comments(analytics_ws)
    print("Engagement & analytics check completed.")


if __name__ == "__main__":
    main()

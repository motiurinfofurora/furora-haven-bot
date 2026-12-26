#!/usr/bin/env python3
"""Private, footage-grounded Furora Haven Clip Mode worker.

Source videos and intermediate frames live only in the ephemeral Actions runner.
No source clip is committed, released, or published. This mode is intentionally
isolated from the Story Queue / Story Lock generator.
"""
import base64
import json
import os
import html
import hashlib
import subprocess
import tempfile
import shutil
from pathlib import Path

import requests

BOT = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT = os.environ["TELEGRAM_CHAT_ID"]
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
API = f"https://api.telegram.org/bot{BOT}"
MAX_BYTES = 20 * 1024 * 1024
MAX_DURATION = 12.5
MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.1-flash-lite"]


def run(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True)


def tg(method, **data):
    response = requests.post(f"{API}/{method}", data=data, timeout=90)
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {payload}")
    return payload["result"]


def gemini(parts, label):
    if not GEMINI_KEY:
        raise RuntimeError("GEMINI_API_KEY is missing; Clip Mode cannot truthfully analyze footage.")
    last = None
    for model in MODELS:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            response = requests.post(url, params={"key": GEMINI_KEY}, json={
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": 0.35, "responseMimeType": "application/json"}
            }, timeout=120)
            if response.status_code in (429, 500, 502, 503):
                last = RuntimeError(f"{model} HTTP {response.status_code}: {response.text[:250]}")
                continue
            response.raise_for_status()
            body = response.json()
            text = "".join(p.get("text", "") for p in body["candidates"][0]["content"]["parts"])
            return json.loads(text)
        except Exception as exc:
            last = exc
    raise RuntimeError(f"Gemini {label} failed on all fallback models: {last}")


def ffprobe(path):
    raw = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", str(path)]).stdout.strip()
    duration = float(raw or 0)
    if duration <= 0 or duration > MAX_DURATION:
        raise ValueError(f"{path.name}: duration {duration:.1f}s; allowed maximum is 12 seconds.")
    return duration


def sample_frames(src, duration, out_dir, index):
    # Three evenly distributed frames give Gemini evidence across the clip,
    # rather than asking it to infer a whole story from one thumbnail.
    frames = []
    for j, fraction in enumerate((0.18, 0.52, 0.84), 1):
        at = max(0.05, min(duration - 0.05, duration * fraction))
        target = out_dir / f"clip_{index}_frame_{j}.jpg"
        run(["ffmpeg", "-y", "-ss", f"{at:.3f}", "-i", str(src),
             "-frames:v", "1", "-vf", "scale=768:-2", "-q:v", "3", str(target)])
        frames.append(target)
    return frames


def analyze_clips(paths, durations, frame_sets):
    parts = [{
        "text": (
            "You are a visual evidence analyst for a family-friendly animal short. "
            "Inspect the attached frames in order; each group belongs to the clip label immediately before it. "
            "Do not infer events outside the sampled images. Return JSON only with key clips, an array of objects "
            "containing clip_number, visible_subjects, species_if_confident, setting, observable_actions, "
            "emotion_if_visually_supported, strongest_moment, continuity_notes, visual_quality_1_to_5, "
            "uncertainties. Be conservative; say unknown rather than guess."
        )
    }]
    for i, (duration, frames) in enumerate(zip(durations, frame_sets), 1):
        parts.append({"text": f"CLIP {i}; duration {duration:.2f} seconds; frames follow in chronological order."})
        for frame in frames:
            parts.append({"inline_data": {"mime_type": "image/jpeg",
                                          "data": base64.b64encode(frame.read_bytes()).decode("ascii")}})
    result = gemini(parts, "visual analysis")
    clips = result.get("clips")
    if not isinstance(clips, list) or len(clips) != len(paths):
        raise RuntimeError("Gemini visual analysis returned an incomplete clip-by-clip report.")
    return clips


def create_footage_story(analysis, total_duration):
    prompt = (
        "Create a short, emotionally engaging Furora Haven story strictly from this observed-footage report. "
        "No invented rescue, danger, reunion, dialogue, motives, or action. Do not claim a payoff that is not visible. "
        "If clips do not plausibly belong together, frame them honestly as a visual animal-moment montage, not one event. "
        "Use a fast action-led opening only if the report supports it. Return JSON with title, story_type "
        "(single_moment|connected_sequence|honest_montage), evidence_summary, voiceover (35-65 natural US-English words; "
        "or empty string if narration would overstate evidence), opening_caption (max 6 words, factual), "
        "closing_caption (max 7 words, factual), clip_order (1-based clip numbers), and edit_notes. "
        f"Target finished runtime about {min(40, max(18, round(total_duration + 5)))} seconds. "
        "Keep tone warm and authentic; never force a heartwarming twist."
    )
    return gemini([{"text": prompt + "\nOBSERVED FOOTAGE REPORT:\n" + json.dumps(analysis, ensure_ascii=False)}],
                  "footage-grounded story generation")


def render(paths, durations, story, root):
    order = story.get("clip_order", list(range(1, len(paths) + 1)))
    if sorted(order) != list(range(1, len(paths) + 1)):
        raise RuntimeError("Story editor returned an invalid clip order.")
    voice = str(story.get("voiceover", "")).strip()
    rendered = []
    for rank, clip_no in enumerate(order, 1):
        src = paths[clip_no - 1]
        duration = min(durations[clip_no - 1], 50.0 / len(paths))
        out = root / f"edit_{rank}.mp4"
        # Fill vertical frame without stretching; center crop, restrained grade,
        # light sharpening, consistent frame rate and normalized source audio.
        vf = ("scale=1080:1920:force_original_aspect_ratio=increase,"
              "crop=1080:1920,setsar=1,fps=30,"
              "eq=contrast=1.035:saturation=1.06:brightness=0.005,"
              "unsharp=5:5:0.30:3:3:0.12")
        audio_probe = run(["ffprobe", "-v", "error", "-select_streams", "a:0",
                           "-show_entries", "stream=index", "-of", "csv=p=0", str(src)]).stdout.strip()
        if audio_probe:
            command = ["ffmpeg", "-y", "-i", str(src), "-t", f"{duration:.3f}",
                       "-vf", vf, "-af", "loudnorm=I=-18:TP=-2:LRA=11",
                       "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                       "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
        else:
            command = ["ffmpeg", "-y", "-i", str(src), "-f", "lavfi", "-i",
                       "anullsrc=channel_layout=stereo:sample_rate=44100", "-t", f"{duration:.3f}",
                       "-vf", vf, "-map", "0:v:0", "-map", "1:a:0",
                       "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                       "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out)]
        run(command)
        rendered.append(out)

    listing = root / "concat.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in rendered), encoding="utf-8")
    joined = root / "joined.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
         "-c", "copy", "-movflags", "+faststart", str(joined)])

    final = root / "furora_clip_preview.mp4"
    if voice:
        # Original clip sound remains gently audible under narration.
        voice_mp3 = root / "voice.mp3"
        subprocess.run(["edge-tts", "--voice", "en-US-JennyNeural", "--text", voice,
                        "--write-media", str(voice_mp3)], check=True, capture_output=True, text=True)
        run(["ffmpeg", "-y", "-i", str(joined), "-i", str(voice_mp3),
             "-filter_complex", "[0:a]volume=0.28[orig];[orig][1:a]amix=inputs=2:duration=first:dropout_transition=2[a]",
             "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-movflags", "+faststart", str(final)])
    else:
        final.write_bytes(joined.read_bytes())
    return final


def main():
    batch = os.environ.get("CLIP_BATCH_ID", "unknown")
    items = json.loads(os.environ["CLIP_FILES_JSON"])
    if not 1 <= len(items) <= 5:
        raise ValueError("Clip Mode accepts 1–5 videos per batch.")
    with tempfile.TemporaryDirectory(prefix="furora-private-clip-") as td:
        root = Path(td)
        sources, durations, frame_sets = [], [], []
        seen_hashes = set()
        for i, item in enumerate(items, 1):
            meta = tg("getFile", file_id=item["file_id"])
            rel = meta.get("file_path", "")
            if not rel:
                raise RuntimeError(f"Telegram did not return a file path for clip {i}.")
            src = root / f"source_{i}.mp4"
            total = 0
            with requests.get(f"https://api.telegram.org/file/bot{BOT}/{rel}",
                              stream=True, timeout=120) as response:
                response.raise_for_status()
                with src.open("wb") as out:
                    for chunk in response.iter_content(1024 * 1024):
                        if chunk:
                            total += len(chunk)
                            if total > MAX_BYTES:
                                raise ValueError(f"Clip {i} exceeds the configured 20 MB limit.")
                            out.write(chunk)
            digest = hashlib.sha256(src.read_bytes()).hexdigest()
            if digest in seen_hashes:
                raise ValueError(f"Clip {i} is byte-for-byte identical to an earlier clip in this batch; duplicate reel creation was stopped.")
            seen_hashes.add(digest)
            duration = ffprobe(src)
            sources.append(src)
            durations.append(duration)
            frame_sets.append(sample_frames(src, duration, root, i))

        analysis = analyze_clips(sources, durations, frame_sets)
        story = create_footage_story(analysis, sum(durations))
        preview = render(sources, durations, story, root)

        # Keep a short-lived private Actions artifact as a recovery copy.
        # The runner workspace is not a public URL and is never used for publishing.
        output_dir = Path(os.environ.get("GITHUB_WORKSPACE", ".")) / "clip_mode_output"
        output_dir.mkdir(parents=True, exist_ok=True)
        saved_preview = output_dir / f"{batch}_preview.mp4"
        shutil.copy2(preview, saved_preview)
        (output_dir / f"{batch}_story.json").write_text(
            json.dumps({"analysis": analysis, "story": story}, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        # Send factual analysis/story notes as a separate Telegram message.
        summary = (
            "🔎 <b>Clip analysis complete</b>\n"
            + "\n".join(f"Clip {c.get('clip_number', i)}: {html.escape(str(c.get('visible_subjects', ''))[:180])}"
                         for i, c in enumerate(analysis, 1))
            + f"\n\n📝 <b>{html.escape(str(story.get('title', 'Animal Moments'))[:180])}</b>"
            + f"\nType: {html.escape(str(story.get('story_type', 'honest_montage')))}"
            + f"\nStory: {html.escape(str(story.get('evidence_summary', ''))[:700])}"
            + "\n\nPreview only — nothing has been published."
        )
        tg("sendMessage", chat_id=CHAT, text=summary, parse_mode="HTML")
        caption = (f"🎬 Furora Haven Clip Mode preview\nBatch: {batch}\n"
                   f"Clips analyzed: {len(sources)}\n"
                   "Footage-grounded edit • Not published")
        with preview.open("rb") as video:
            queue_row = str(os.environ.get("CLIP_QUEUE_ROW", "")).strip()
            reply_markup = {
                "inline_keyboard": [[
                    {"text": "✅ Approve Edit", "callback_data": f"CLIP_APPROVE_{queue_row}"},
                    {"text": "❌ Reject Edit", "callback_data": f"CLIP_REJECT_{queue_row}"}
                ]]
            } if queue_row.isdigit() and int(queue_row) >= 2 else None
            send_data = {"chat_id": CHAT, "caption": caption, "supports_streaming": "true"}
            if reply_markup:
                send_data["reply_markup"] = json.dumps(reply_markup)
            response = requests.post(f"{API}/sendVideo",
                data=send_data,
                files={"video": ("furora_clip_preview.mp4", video, "video/mp4")}, timeout=240)
            response.raise_for_status()
            if not response.json().get("ok"):
                raise RuntimeError(f"Telegram preview upload failed: {response.text[:400]}")
        print(f"FURORA_CLIP_PREVIEW_SENT batch={batch} clips={len(sources)} story_type={story.get('story_type')}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        message = f"❌ Clip Mode failed safely: {str(exc)[:900]}"
        try:
            tg("sendMessage", chat_id=CHAT, text=message)
        finally:
            raise

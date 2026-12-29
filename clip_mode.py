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
from PIL import Image, ImageDraw

BOT = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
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


def notify_progress(stage, detail=""):
    """Send a short Telegram heartbeat; never let notification failure hide the real stage."""
    if not BOT or not CHAT:
        print(f"CLIP_PROGRESS stage={stage} detail={detail}", flush=True)
        return
    message = f"⏳ <b>Furora Haven Clip Mode</b>\nStage: {html.escape(str(stage))}"
    if detail:
        message += "\n" + html.escape(str(detail)[:700])
    try:
        tg("sendMessage", chat_id=CHAT, text=message, parse_mode="HTML")
    except Exception as exc:
        print(f"CLIP_PROGRESS_NOTIFY_FAILED stage={stage}: {type(exc).__name__}: {exc}", flush=True)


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
            candidates = body.get("candidates") or []
            if not candidates:
                prompt_feedback = body.get("promptFeedback") or {}
                raise RuntimeError(
                    f"{model} returned no candidates; prompt feedback: "
                    f"{json.dumps(prompt_feedback, ensure_ascii=False)[:300]}"
                )
            content = candidates[0].get("content") or {}
            response_parts = content.get("parts") or []
            text = "".join(
                str(part.get("text", "")) for part in response_parts
                if isinstance(part, dict) and part.get("text")
            ).strip()
            if not text:
                raise RuntimeError(f"{model} returned an empty text response.")
            # Gemini may wrap JSON in Markdown fences. Strip only the outer fence.
            if text.startswith("```"):
                text = text.split("\n", 1)[-1]
                if text.rstrip().endswith("```"):
                    text = text.rstrip()[:-3].strip()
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
    # Dense timestamped samples help the editor find the exact action peak.
    fractions = (0.06, 0.16, 0.26, 0.36, 0.46, 0.56, 0.66, 0.76, 0.86, 0.94)
    samples = []
    for j, fraction in enumerate(fractions, 1):
        at = max(0.05, min(duration - 0.05, duration * fraction))
        target = out_dir / f"clip_{index}_frame_{j}.jpg"
        run(["ffmpeg", "-y", "-ss", f"{at:.3f}", "-i", str(src),
             "-frames:v", "1", "-vf", "scale=768:-2", "-q:v", "3", str(target)])
        samples.append({"path": target, "time": at})
    return samples


def analyze_clips(paths, durations, frame_sets):
    parts = [{
        "text": (
            "You are a frame-accurate visual editor and evidence analyst for a family-friendly animal Short. "
            "Each image is labelled with its exact timestamp and source clip. Inspect every frame in order. "
            "Identify the most compelling visible action peak: movement, expression, interaction, splash, jump, "
            "turn, play, close-up or another genuinely engaging visual. Never invent unseen action. "
            "Return JSON only with key clips, exactly one object per source, containing clip_number, visible_subjects, "
            "species_if_confident, setting, observable_actions, emotion_if_visually_supported, strongest_moment, "
            "strongest_moment_start_seconds, strongest_moment_end_seconds, action_intensity_1_to_5, "
            "visual_quality_1_to_5, continuity_notes, uncertainties. The strongest-moment time range must be "
            "inside that clip and normally 1.2-3.5 seconds. Do not assume Telegram upload order is story order."
        )
    }]
    for i, (duration, samples) in enumerate(zip(durations, frame_sets), 1):
        parts.append({"text": f"SOURCE CLIP {i}; duration {duration:.2f}s. Timestamped frames follow."})
        for sample in samples:
            parts.append({"text": f"CLIP {i} FRAME AT {sample['time']:.2f} SECONDS:"})
            parts.append({"inline_data": {"mime_type": "image/jpeg",
                                          "data": base64.b64encode(sample["path"].read_bytes()).decode("ascii")}})
    result = gemini(parts, "timestamped visual and highlight analysis")
    # Models sometimes return the requested clips array directly instead of
    # wrapping it in {"clips": [...]}. Accept both shapes, but validate strictly.
    if isinstance(result, list):
        clips = result
    elif isinstance(result, dict):
        clips = result.get("clips")
    else:
        clips = None
    if not isinstance(clips, list) or len(clips) != len(paths):
        actual = type(result).__name__
        raise RuntimeError(
            "Gemini visual analysis returned an invalid clip report "
            f"(expected a {len(paths)}-item list or an object containing 'clips'; got {actual})."
        )
    if not all(isinstance(item, dict) for item in clips):
        raise RuntimeError("Gemini visual analysis included a non-object clip entry.")
    return clips


def create_footage_story(analysis, total_duration):
    prompt = (
        "Act as a professional short-form animal-video editor. The user may have uploaded source clips in random "
        "order. You MUST decide narrative order from visible actions, not upload order. Make one coherent 9:16 Short, "
        "or an honest animal montage if clips do not show one connected event. Never invent danger, rescue, contact, "
        "relationship, motives or outcome. A strong visual HOOK is mandatory: choose the most compelling real action "
        "moment from any source. Return hook_clip (1-based), hook_start_seconds and hook_end_seconds based on the "
        "timestamped evidence. This 1.5-2.8 second highlight is extracted separately and placed FIRST as a cold open; "
        "then the ordered story sequence follows. The hook must NOT be repeated in the following story sequence: exclude its exact time range from that source clip's later segment. "
        "Return segments with one object per source clip: clip_number, start_seconds, end_seconds, role "
        "(hook_support|story|payoff), in the best narrative order. Trim dead air and weak lead-in/outro. "
        "Use each source only if it contributes. Also return unused_clip_numbers. "
        "Return JSON keys title, story_type (single_moment|connected_sequence|honest_montage), evidence_summary, "
        "voiceover (0-35 natural US-English words; default to empty when original animal/action audio is meaningful; narrate only essential context not already obvious on screen; never talk over a distinct animal call or key action sound), hook_clip, "
        "hook_start_seconds, hook_end_seconds, segments, unused_clip_numbers, opening_caption (max 6 factual words), "
        "closing_caption (max 7 factual words), clip_order and edit_notes. No clickbait or invented action. "
        f"Final edit must be 18-50 seconds; source runtime is {total_duration:.1f}s."
    )
    story = gemini([{"text": prompt + "\nTIMESTAMPED OBSERVED FOOTAGE REPORT:\n" +
                     json.dumps(analysis, ensure_ascii=False)}], "story order, highlight hook and segment edit plan")
    # A one-item JSON array is a common model formatting variation.
    if isinstance(story, list) and len(story) == 1 and isinstance(story[0], dict):
        story = story[0]
    if not isinstance(story, dict):
        raise RuntimeError("The editor returned an invalid story response; expected a JSON object.")
    if not isinstance(story.get("segments"), list) or not story["segments"]:
        raise RuntimeError("The editor did not return a usable timestamped segment plan.")
    if not all(isinstance(item, dict) for item in story["segments"]):
        raise RuntimeError("The editor returned an invalid segment entry; each segment must be a JSON object.")
    return story


def _prepare_transparent_logo(source, destination):
    """Remove edge-connected near-white background while preserving enclosed white artwork."""
    with Image.open(source) as original:
        rgba = original.convert("RGBA")
    transparent = (255, 255, 255, 0)
    for point in ((0, 0), (rgba.width - 1, 0), (0, rgba.height - 1), (rgba.width - 1, rgba.height - 1)):
        ImageDraw.floodfill(rgba, point, transparent, thresh=48)
    bbox = rgba.getchannel("A").getbbox()
    if not bbox:
        raise RuntimeError("Furora Haven logo background removal produced an empty image.")
    rgba.crop(bbox).save(destination, format="PNG", optimize=True)


def render(paths, durations, story, root):
    segments = story.get("segments") or []
    by_clip = {}
    for item in segments:
        try:
            clip_no = int(item.get("clip_number"))
            if clip_no < 1 or clip_no > len(paths) or clip_no in by_clip:
                continue
            start = max(0.0, float(item.get("start_seconds", 0)))
            end = min(float(durations[clip_no - 1]), float(item.get("end_seconds", durations[clip_no - 1])))
            if end - start >= 0.75:
                by_clip[clip_no] = {"clip_number": clip_no, "start": start, "end": end,
                                    "role": str(item.get("role", "story"))}
        except (TypeError, ValueError, IndexError):
            continue

    # Retain omitted source clips as full segments only when Gemini did not
    # explicitly classify them as unused.
    unused = set()
    for value in story.get("unused_clip_numbers", []):
        try:
            unused.add(int(value))
        except (TypeError, ValueError):
            pass
    for clip_no, duration in enumerate(durations, 1):
        if clip_no not in by_clip and clip_no not in unused:
            by_clip[clip_no] = {"clip_number": clip_no, "start": 0.0, "end": duration, "role": "story"}

    raw_order = story.get("clip_order")
    try:
        order = [int(value) for value in raw_order] if isinstance(raw_order, list) else []
    except (TypeError, ValueError):
        order = []
    if len(order) == len(paths) and sorted(order) == list(range(1, len(paths) + 1)):
        ordered = [by_clip[n] for n in order if n in by_clip]
    else:
        # Gemini's segment array is itself requested in narrative order.
        ordered = list(by_clip.values())
    if not ordered:
        raise RuntimeError("No usable source segments were selected for the final Short.")

    total_selected = sum(s["end"] - s["start"] for s in ordered)
    if total_selected < 17.5:
        # If the AI cut too aggressively, use the complete source footage.
        ordered = [{"clip_number": i, "start": 0.0, "end": d, "role": "story"}
                   for i, d in enumerate(durations, 1)]
        total_selected = sum(durations)
    if total_selected < 17.5:
        raise RuntimeError(
            f"Usable source footage is only {total_selected:.1f}s. "
            "Send more footage for an 18-50 second Short; the editor will not fake or loop scenes."
        )

    try:
        hook_clip = int(story.get("hook_clip"))
        hook_start = max(0.0, float(story.get("hook_start_seconds", 0)))
        hook_end = min(float(durations[hook_clip - 1]), float(story.get("hook_end_seconds", 0)))
        if hook_clip < 1 or hook_clip > len(paths) or hook_end - hook_start < 0.8:
            raise ValueError("Invalid hook timestamp")
    except (TypeError, ValueError, IndexError):
        # Deterministic fallback: strongest visual-analysis score, not upload order.
        scores = story.get("clip_scores") or {}
        best_idx = max(range(len(durations)), key=lambda i: float(scores.get(str(i + 1), 0) or 0))
        hook_clip = best_idx + 1
        hook_start = max(0.0, min(durations[best_idx] - 2.2, durations[best_idx] * 0.35))
        hook_end = min(durations[best_idx], hook_start + 2.2)

    hook_duration = min(2.8, hook_end - hook_start)
    hook_path = root / "opening_hook.mp4"
    render_one(paths[hook_clip - 1], hook_start, hook_duration, hook_path)

    # Exclude the exact cold-open interval from the later sequence so the
    # opening action is not accidentally replayed as an identical shot.
    de_duplicated = []
    for segment in ordered:
        if segment["clip_number"] != hook_clip:
            de_duplicated.append(segment)
            continue
        left = {"clip_number": hook_clip, "start": segment["start"],
                "end": min(segment["end"], hook_start), "role": segment["role"]}
        right = {"clip_number": hook_clip, "start": max(segment["start"], hook_end),
                 "end": segment["end"], "role": segment["role"]}
        if left["end"] - left["start"] >= 0.75:
            de_duplicated.append(left)
        if right["end"] - right["start"] >= 0.75:
            de_duplicated.append(right)

    # Preserve the story plan order, but if the editor trimmed too aggressively,
    # append unused source ranges (never the already-used hook) to reach runtime.
    ordered = de_duplicated
    selected_runtime = sum(max(0, s["end"] - s["start"]) for s in ordered) + hook_duration
    if selected_runtime < 17.5:
        for clip_no, clip_duration in enumerate(durations, 1):
            if clip_no == hook_clip:
                candidates = [
                    (0.0, min(hook_start, clip_duration)),
                    (max(hook_end, 0.0), clip_duration),
                ]
            else:
                candidates = [(0.0, clip_duration)]
            already = [(s["start"], s["end"]) for s in ordered if s["clip_number"] == clip_no]
            for start, end in candidates:
                if end - start < 0.75:
                    continue
                # Avoid adding a full clip range already represented in the edit.
                if any(a <= start + 0.05 and b >= end - 0.05 for a, b in already):
                    continue
                ordered.append({"clip_number": clip_no, "start": start, "end": end, "role": "story"})
                selected_runtime += end - start
                if selected_runtime >= 17.5:
                    break
            if selected_runtime >= 17.5:
                break
    if selected_runtime < 17.5:
        raise RuntimeError(
            f"After removing the repeated hook, only {selected_runtime:.1f}s of unique footage remains. "
            "Send more footage; Clip Mode will not duplicate the hook to fake runtime."
        )

    sequence = [hook_path]
    remaining = 50.0 - hook_duration
    for rank, segment in enumerate(ordered, 1):
        if remaining < 0.75:
            break
        duration = min(segment["end"] - segment["start"], remaining)
        if duration < 0.75:
            continue
        out = root / f"edit_{rank}.mp4"
        render_one(paths[segment["clip_number"] - 1], segment["start"], duration, out)
        sequence.append(out)
        remaining -= duration

    # Join shots with short, clean dissolves instead of visibly abrupt hard cuts.
    # The transition is deliberately subtle so animal movement remains readable.
    joined = root / "joined.mp4"
    shot_durations = [
        float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                   "-of", "default=nw=1:nk=1", str(p)]).stdout.strip())
        for p in sequence
    ]
    transition = 0.22
    graph = []
    for i in range(len(sequence)):
        graph.append(f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS,fps=30,format=yuv420p[v{i}]")
        graph.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[a{i}]")
    v_prev, a_prev = "v0", "a0"
    elapsed = shot_durations[0]
    for i in range(1, len(sequence)):
        v_next, a_next = f"vx{i}", f"ax{i}"
        offset = max(0.0, elapsed - transition)
        graph.append(f"[{v_prev}][v{i}]xfade=transition=fade:duration={transition:.2f}:offset={offset:.3f}[{v_next}]")
        graph.append(f"[{a_prev}][a{i}]acrossfade=d=0.16:c1=tri:c2=tri[{a_next}]")
        elapsed += shot_durations[i] - transition
        v_prev, a_prev = v_next, a_next
    run(["ffmpeg", "-y", *sum((["-i", str(p)] for p in sequence), []),
         "-filter_complex", ";".join(graph),
         "-map", f"[{v_prev}]", "-map", f"[{a_prev}]",
         "-c:v", "libx264", "-preset", "slow", "-crf", "17",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", str(joined)])

    final = root / "furora_clip_preview.mp4"
    base_video = root / "furora_clip_narrated.mp4"
    joined_duration = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                  "-of", "default=nw=1:nk=1", str(joined)]).stdout.strip() or 0)
    voice = str(story.get("voiceover", "")).strip()
    if voice:
        voice_mp3 = root / "voice.mp3"
        subprocess.run(["edge-tts", "--voice", "en-US-JennyNeural", "--text", voice,
                        "--write-media", str(voice_mp3)], check=True, capture_output=True, text=True)
        # Preserve natural animal/location sound. End narration before the branded
        # outro so the final beat is music + logo only, never a voiceover.
        narration_window = max(0.0, joined_duration - 2.6)
        narration_fade_start = max(0.0, narration_window - 0.35)
        run(["ffmpeg", "-y", "-i", str(joined), "-i", str(voice_mp3),
             "-filter_complex",
             f"[0:a]volume=0.92[ambience];[1:a]atrim=duration={narration_window:.3f},"
             f"asetpts=PTS-STARTPTS,afade=t=out:st={narration_fade_start:.3f}:d=0.35,volume=0.68[voice];"
             "[ambience][voice]amix=inputs=2:duration=first:dropout_transition=1.2,"
             "alimiter=limit=0.94[a]",
             "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-movflags", "+faststart", str(base_video)])
    else:
        # No unnecessary narration: keep the original animal/action audio intact.
        base_video.write_bytes(joined.read_bytes())

    # Match Story Mode branding: keep the story footage clean, then softly
    # fade the Furora Haven logo over the moving final shot (no hard end card).
    logo = Path(__file__).with_name("logo.png")
    bgm = Path(__file__).with_name("bgm.mp3")
    if not logo.is_file():
        raise RuntimeError("Furora Haven logo.png is missing from the repository; branded export stopped.")
    if not bgm.is_file():
        raise RuntimeError("Furora Haven bgm.mp3 is missing from the repository; branded export stopped.")
    duration_raw = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(base_video)]).stdout.strip()
    duration = float(duration_raw or 0)
    if not 18 <= duration <= 50:
        raise RuntimeError(f"Pre-outro video duration is invalid: {duration:.1f}s (required 18-50s).")
    outro_duration = min(2.6, duration)
    outro_start = max(0.0, duration - outro_duration)
    transparent_logo = root / "furora_logo_transparent.png"
    _prepare_transparent_logo(logo, transparent_logo)

    # A restrained music bed now runs under the complete edit. Original animal
    # audio remains dominant; the music gently lifts for the logo outro.
    music_fade_out_start = max(0.0, duration - 1.35)
    logo_width = 430
    filter_complex = (
        f"[0:v]eq=brightness=-0.11:contrast=1.025:enable='between(t,{outro_start:.3f},{duration:.3f})'[bg];"
        f"[2:v]scale={logo_width}:-1,format=rgba,"
        f"fade=t=in:st={outro_start:.3f}:d=0.65:alpha=1[brand];"
        # Lower safe-area placement avoids covering the animal's face/action.
        f"[bg][brand]overlay=(W-w)/2:H-h-230:enable='between(t,{outro_start:.3f},{duration:.3f})'[v];"
        f"[0:a]atrim=duration={duration:.3f},asetpts=PTS-STARTPTS,volume=1.0[original];"
        f"[1:a]atrim=duration={duration:.3f},asetpts=PTS-STARTPTS,"
        "afade=t=in:st=0:d=0.9,"
        f"afade=t=out:st={music_fade_out_start:.3f}:d=1.35,"
        f"volume='if(gte(t,{outro_start:.3f}),0.14,0.075)'[music];"
        "[original][music]amix=inputs=2:duration=first:dropout_transition=0,"
        "alimiter=limit=0.96[a]"
    )

    run(["ffmpeg", "-y", "-i", str(base_video), "-stream_loop", "-1", "-i", str(bgm),
         "-loop", "1", "-i", str(transparent_logo),
         "-filter_complex", filter_complex, "-map", "[v]", "-map", "[a]",
         "-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "slow", "-crf", "17",
         "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", str(final)])
    return final


def validate_final_video(path):
    raw = run(["ffprobe", "-v", "error", "-show_entries",
               "format=duration:stream=codec_type,width,height",
               "-of", "json", str(path)]).stdout
    info = json.loads(raw)
    duration = float(info.get("format", {}).get("duration", 0) or 0)
    video = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    width, height = int(video.get("width", 0)), int(video.get("height", 0))
    if not 18 <= duration <= 50:
        raise RuntimeError(f"Final Short duration validation failed: {duration:.1f}s (required 18-50s).")
    if width != 1080 or height != 1920:
        raise RuntimeError(f"Final Short dimensions validation failed: {width}x{height} (required 1080x1920).")
    return {"duration": round(duration, 2), "width": width, "height": height}


def render_one(src, start, duration, output):
    # High-quality 9:16 upscale for low-resolution Flow/source clips.
    # Lanczos preserves edges; light denoise controls compression noise before sharpening.
    # Fill the 9:16 canvas with a softly blurred version of the footage,
    # then place a clean, fully visible foreground on top. This avoids cropping
    # animal faces/bodies from landscape clips while retaining a full-screen look.
    vf = ("split=2[background][foreground];"
          "[background]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
          "crop=1080:1920,boxblur=22:10,eq=brightness=-0.16:saturation=0.82[blurred];"
          "[foreground]scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos[sharp];"
          "[blurred][sharp]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,"
          "hqdn3d=0.8:0.8:2.0:2.0,"
          "eq=contrast=1.025:saturation=1.055:brightness=0.002,"
          "unsharp=5:5:0.32:3:3:0.10[v]")
    has_audio = bool(run(["ffprobe", "-v", "error", "-select_streams", "a:0",
                          "-show_entries", "stream=index", "-of", "csv=p=0", str(src)]).stdout.strip())
    command = ["ffmpeg", "-y", "-ss", f"{start:.3f}", "-i", str(src)]
    if not has_audio:
        command += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    command += ["-t", f"{duration:.3f}", "-filter_complex", vf, "-map", "[v]"]
    if has_audio:
        # Keep authentic location/action sound; use only gentle peak control.
        command += ["-map", "0:a:0", "-af",
                    "acompressor=threshold=0.12:ratio=1.5:attack=20:release=250,alimiter=limit=0.96"]
    else:
        command += ["-map", "1:a:0", "-shortest"]
    command += ["-c:v", "libx264", "-preset", "slow", "-crf", "17",
                "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "44100", "-movflags", "+faststart", str(output)]
    run(command)


def main():
    batch = os.environ.get("CLIP_BATCH_ID", "unknown")
    if not BOT or not CHAT:
        raise RuntimeError("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is missing in GitHub Actions secrets.")
    raw_items = os.environ.get("CLIP_FILES_JSON", "").strip()
    if not raw_items:
        raise RuntimeError("CLIP_FILES_JSON input is empty; Telegram clip IDs were not passed to the worker.")
    items = json.loads(raw_items)
    if not isinstance(items, list) or not 1 <= len(items) <= 5:
        raise ValueError("Clip Mode accepts 1–5 videos per batch.")
    notify_progress("Worker started", f"Batch: {batch} • Clips received: {len(items)}. I am checking the uploads now.")
    with tempfile.TemporaryDirectory(prefix="furora-private-clip-") as td:
        root = Path(td)
        sources, durations, frame_sets = [], [], []
        seen_hashes = set()
        for i, item in enumerate(items, 1):
            notify_progress("Downloading clips", f"Batch {batch}: downloading clip {i}/{len(items)}.")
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

        total_source_duration = sum(durations)
        if total_source_duration < 18:
            raise RuntimeError(
                f"Received only {total_source_duration:.1f}s of source footage. "
                "Furora Haven Shorts must be at least 18 seconds; send more clips in the same batch."
            )
        notify_progress("Analyzing footage", f"Downloaded {len(sources)} clips ({total_source_duration:.1f}s). Gemini is inspecting the actual footage.")
        analysis = analyze_clips(sources, durations, frame_sets)
        notify_progress("Building story", "Visual analysis is complete. Creating a footage-grounded edit plan.")
        story = create_footage_story(analysis, total_source_duration)
        story["clip_scores"] = {
            str(item.get("clip_number", i + 1)): (
                float(item.get("action_intensity_1_to_5", 0) or 0) * 2
                + float(item.get("visual_quality_1_to_5", 0) or 0)
            )
            for i, item in enumerate(analysis)
        }
        notify_progress("Rendering video", "Story plan is ready. Rendering the 9:16 Short; this can take several minutes.")
        preview = render(sources, durations, story, root)
        final_specs = validate_final_video(preview)
        notify_progress("Render complete", f"Video validated: {final_specs['duration']:.1f}s • {final_specs['width']}×{final_specs['height']}. Sending your preview.")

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
            + f"\nHook: Clip {html.escape(str(story.get('hook_clip', 'N/A')))} "
              f"({float(story.get('hook_start_seconds', 0) or 0):.1f}s–{float(story.get('hook_end_seconds', 0) or 0):.1f}s)"
            + f"\nEdit order: {html.escape(str(story.get('clip_order', 'AI-selected segment order')))}"
            + f"\nFinal: {final_specs['duration']:.1f}s • {final_specs['width']}×{final_specs['height']}"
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
        print(f"FURORA_CLIP_PREVIEW_SENT batch={batch} clips={len(sources)} story_type={story.get('story_type')}", flush=True)
        notify_progress("Preview sent", f"Batch {batch}: preview is ready. Please review it in Telegram.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        batch = os.environ.get("CLIP_BATCH_ID", "unknown")
        detail = f"{type(exc).__name__}: {str(exc)}"
        print(f"FURORA_CLIP_FAILED batch={batch} {detail}", flush=True)
        if BOT and CHAT:
            try:
                tg("sendMessage", chat_id=CHAT,
                   text=f"❌ <b>Furora Haven Clip Mode failed</b>\nBatch: <code>{html.escape(batch)}</code>\nStage error: <code>{html.escape(detail[:1200])}</code>\nNo video was published.")
            except Exception as notify_exc:
                print(f"CLIP_FAILURE_NOTIFY_FAILED: {type(notify_exc).__name__}: {notify_exc}", flush=True)
        raise

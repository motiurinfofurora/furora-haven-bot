import os
import re
import gc
import json
import math
import time
import html
import asyncio
import tempfile
import subprocess
import wave
import hashlib
import base64
import random
from array import array
from typing import List, Dict, Tuple

import requests
import gspread
from google.oauth2.service_account import Credentials
import edge_tts
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance, ImageOps

VOICE_NAME = os.environ.get("FURORA_VOICE", "en-US-AriaNeural")
GITHUB_REPO = os.environ.get("GITHUB_REPOSITORY", "motiurinfofurora/furora-haven-bot")
SHEET_NAME = "Furora_Queue"
LOGO_FILE_CANDIDATES = ("logo.webp", "logo.png", "logo.jpg")

BGM_VOICE_VOLUME = 1.0  # BGM is normalized to a clear, narration-safe bed before mixing


ANIMAL_SOUND_SEARCH_MAP = [
    (("golden retriever", "puppy", "dog"), "dog barking"),
    (("kitten", "cat"), "cat meowing"),
    (("duckling", "duck"), "duck quacking"),
    (("owl",), "owl hooting"),
    (("bird",), "bird chirping"),
    (("horse",), "horse neighing"),
    (("rabbit", "bunny"), "rabbit squeaking"),
    (("fox",), "fox vocalization"),
    (("deer",), "deer call"),
    # Action Foley is only searched when the story text actually signals that action.
    (("splash", "splashes", "splashed", "puddle"), "water splash sound effect"),
    (("running", "trotting", "walking", "footsteps", "paws"), "soft footsteps on grass"),
    (("flapping", "wings", "flutter", "flying"), "bird wings flapping sound effect"),
    (("rustling", "rustle", "leaves"), "leaves rustling sound effect"),
    (("jumping", "jump", "leap", "hopping", "hop"), "soft whoosh sound effect"),
    (("door", "gate"), "door opening sound effect"),
]
OPENVERSE_AUDIO_API = "https://api.openverse.org/v1/audio/"

VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
FPS = 30
SHOT_TRANSITION_SECONDS = 0.14
MIN_SHORT_DURATION = 20.0
MAX_SHORT_DURATION = 24.0
OUTRO_DURATION = 1.05  # brand mark overlays the moving final shot; no extra end-card duration

# Temporary draft-generation mode: relax visual sourcing coverage so more Shorts
# can be rendered for human approval. Safety, story-lock, originality, render,
# audio, and publishing-approval checks remain enabled.
DRAFT_VISUAL_MODE = True
MIN_VERIFIED_VISUAL_SCENES = 5
MIN_VISUAL_MATCH_SCORE = 65

# Strictly dangerous / policy-violating terms that must still block execution
STRICT_BANNED_WORDS = {
    "blood", "bleeding", "dead", "death", "kill", "killing", "abuse", "torture",
    "trap", "trapped", "injured", "wound", "fire", "wildfire", "fight", "attack",
    "venom", "gun", "weapon", "cruel", "starving", "skeleton",
    "meat", "raw meat", "carcass"
}

# Benign environmental or stylistic words: sanitized/replaced in scripts & keywords instead of crashing
VISUAL_EXCLUDE_TERMS = ("cartoon", "animation", "animated", "illustration", "3d", "cgi", "render", "toy", "plush", "stuffed animal", "drawing", "vector", "clipart", "game", "mascot")

SOFT_SANITIZE_MAP = {
    "ocean": "coast",
    "landscape": "garden",
    "scenery": "park",
    "rain": "breeze",
    "forest canopy": "sunlit trees",
    "branches": "garden path",
    "empty": "quiet",
    "bench": "grass",
    "astronaut": "explorer"
}

REQUIRED_ANIMAL_TAGS = {
    "animal", "animals", "dog", "puppy", "cat", "kitten", "rabbit", "bunny",
    "panda", "red panda", "bird", "owl", "duck", "duckling", "fox", "pet", "pets",
    "squirrel", "deer", "otter", "hedgehog", "hamster", "wildlife", "golden retriever"
}

LATIN_FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def find_font(size: int) -> ImageFont.FreeTypeFont:
    for p in LATIN_FONT_PATHS:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def escape_ff_path(p: str) -> str:
    return os.path.abspath(p).replace("\\", "/").replace("'", "'\\''")


def get_google_sheet():
    creds_json = os.environ.get("GOOGLE_CREDENTIALS", "").strip()
    sheet_id = os.environ.get("SHEET_ID", "").strip()
    if not creds_json or not sheet_id:
        raise RuntimeError("GOOGLE_CREDENTIALS or SHEET_ID is missing.")
    creds = Credentials.from_service_account_info(
        json.loads(creds_json),
        scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"],
    )
    return gspread.authorize(creds).open_by_key(sheet_id).worksheet(SHEET_NAME)


def _apply_soft_replacements(text: str) -> str:
    result = text
    for term, replacement in SOFT_SANITIZE_MAP.items():
        result = re.sub(rf"\b{re.escape(term)}\b", replacement, result, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", result).strip()


def enforce_content_safety(title: str, script: str, keywords: str) -> Tuple[str, str, str]:
    combined = f"{title} {script} {keywords}".lower()
    for bad in STRICT_BANNED_WORDS:
        if re.search(rf"\b{re.escape(bad)}\b", combined):
            raise ValueError(f"Safety Gate Blocked unsafe term '{bad}' to prevent channel restriction.")

    clean_title = _apply_soft_replacements(title)
    clean_script = re.sub(r"\[[^\]]*\]|\([^\)]*\)", " ", script)
    clean_script = _apply_soft_replacements(clean_script)
    clean_keywords = _apply_soft_replacements(keywords)
    return clean_title, clean_script, clean_keywords


def _story_narrative_beats(script: str) -> List[str]:
    """Identify readable beats without requiring long clauses or full stops.

    Short fragments are joined to their neighbors in their original order.
    This is validation-only recovery: the approved script text is never edited,
    expanded, or replaced.
    """
    parts = re.split(
        r"(?<=[.!?])\s+|[;:—]+|,\s*|\s+(?=(?:then|but|while|after|before|until|when|suddenly|finally|instead|so|and)\b)",
        script,
        flags=re.IGNORECASE,
    )
    clauses = []
    for part in parts:
        cleaned = part.strip(" \t,;:-—")
        if cleaned:
            clauses.append(cleaned)

    # Attach fragments shorter than four words to the previous clause. A short
    # opening fragment is carried forward into the next clause instead.
    merged = []
    pending = []
    for clause in clauses:
        count = len(re.findall(r"\b[\w']+\b", clause))
        if count < 4:
            if merged:
                merged[-1] = (merged[-1] + " " + clause).strip()
            else:
                pending.append(clause)
            continue
        if pending:
            clause = " ".join(pending + [clause])
            pending = []
        merged.append(clause)
    if pending and merged:
        merged[0] = " ".join(pending + [merged[0]])
    elif pending:
        merged.extend(pending)

    readable = [
        beat for beat in merged
        if len(re.findall(r"\b[\w']+\b", beat)) >= 4
    ]

    # Some generated 30-48 word narrations arrive as one long sentence with
    # weak or missing punctuation. Recover three render-planning segments
    # from the existing words only; never alter the locked narration itself.
    # Keep short/simple scripts below the normal narration length from being
    # promoted into artificial beats.
    total_words = len(re.findall(r"\b[\w']+\b", script))
    if len(readable) < 3 and total_words >= 30:
        source = script.strip()
        tokens = list(re.finditer(r"\S+", source))
        if len(tokens) >= 30:
            target = len(tokens) / 3.0
            cuts = []
            for fraction in (1, 2):
                desired = round(target * fraction)
                low = max((cuts[-1] + 8) if cuts else 8, desired - 4)
                high = min(len(tokens) - (8 * (2 - fraction)), desired + 4)
                candidates = range(low, high + 1)
                cut = min(candidates, key=lambda idx: (
                    0 if re.search(r"[.!?,;:]$", tokens[idx - 1].group()) else 1,
                    abs(idx - desired)
                ))
                cuts.append(cut)
            bounds = [0] + cuts + [len(tokens)]
            recovered = [
                " ".join(token.group() for token in tokens[bounds[i]:bounds[i + 1]])
                for i in range(3)
            ]
            if all(len(re.findall(r"\b[\w']+\b", beat)) >= 8 for beat in recovered):
                readable = recovered

    return readable


def recover_story_quality_structure(script: str) -> List[str]:
    """Return render-planning beats from the locked script, without rewriting it."""
    return _story_narrative_beats(script)


def validate_story_quality(title: str, script: str, keywords: str) -> None:
    """Preflight the story brief; structural checks are not a virality guarantee."""
    words = re.findall(r"\b[\w']+\b", script)
    if not script.strip():
        raise ValueError("Quality Gate: missing opening hook.")
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", script) if s.strip()]
    if not sentences:
        raise ValueError("Quality Gate: missing opening hook.")
    first_sentence = sentences[0]
    hook_words = re.findall(r"\b[\w']+\b", first_sentence)
    if len(hook_words) < 4:
        raise ValueError("Quality Gate: opening hook must describe a clear visible animal action.")
    weak_openers = ("once upon a time", "there was", "one day", "in a quiet", "meet ", "this is", "today we", "imagine a")
    if first_sentence.lower().startswith(weak_openers):
        raise ValueError("Quality Gate: begin with visible action, surprise, or a compelling question.")
    if len(words) < 30 or len(words) > 48:
        raise ValueError(f"Quality Gate: narration must contain 30-48 words for the target short-form runtime; got {len(words)}.")
    beats = recover_story_quality_structure(script)
    if len(beats) < 3:
        raise ValueError(
            "Quality Gate: story needs at least 3 readable narrative beats "
            "(hook, development, payoff); use clear sentence or clause breaks."
        )
    if len(title.strip()) < 8:
        raise ValueError("Quality Gate: title is too vague.")
    keyword_list = [k.strip() for k in keywords.split(",") if k.strip()]
    if len(keyword_list) != 3:
        raise ValueError("Quality Gate: exactly three episode-specific visual keywords are required.")
    if len(set(k.lower() for k in keyword_list)) != 3:
        raise ValueError("Quality Gate: visual keywords must be distinct.")

def split_clauses_english(script: str) -> List[Dict]:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", script) if s.strip()]
    if not sentences:
        sentences = [script]
    clauses = []
    for s_idx, sent in enumerate(sentences):
        parts = [p.strip() for p in re.split(r"(?<=[,;:])\s+", sent) if p.strip()]
        if s_idx == 0 and parts:
            # Keep the first 12 words as a distinct, fast opening VO beat.
            first_words = parts[0].split()
            if len(first_words) > 12:
                parts = [" ".join(first_words[:12]), " ".join(first_words[12:])] + parts[1:]
        for c_idx, txt in enumerate(parts):
            clauses.append({
                "text": txt,
                "is_hook": (s_idx == 0 and c_idx == 0),
                "is_end": (c_idx == len(parts) - 1),
            })
    return clauses


async def _tts_phrase(text: str, out_mp3: str, rate: str, pitch: str):
    comm = edge_tts.Communicate(text=text, voice=VOICE_NAME, rate=rate, pitch=pitch)
    await comm.save(out_mp3)


def generate_english_voiceover(script: str, work_dir: str) -> Tuple[str, List[Dict]]:
    clauses = split_clauses_english(script)
    seg_files = []
    subtitle_segs = []
    t_cursor = 0.0

    for idx, cl in enumerate(clauses):
        txt = cl["text"]
        rate = "+7%" if cl["is_hook"] else "+2%"
        pitch = "+4Hz" if cl["is_hook"] else "+0Hz"
        pause = 0.18 if cl["is_end"] else 0.08

        raw_mp3 = os.path.join(work_dir, f"vo_{idx}.mp3")
        wav_seg = os.path.join(work_dir, f"vo_{idx}.wav")
        asyncio.run(_tts_phrase(txt, raw_mp3, rate, pitch))

        subprocess.run(
            ["ffmpeg", "-y", "-threads", "2", "-i", raw_mp3, "-ar", "44100", "-ac", "2", wav_seg],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        if os.path.exists(raw_mp3):
            os.remove(raw_mp3)

        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", wav_seg],
            capture_output=True, text=True, check=True
        )
        dur = max(0.2, float(probe.stdout.strip()))
        seg_files.append(wav_seg)

        words = txt.split()
        chunks = [" ".join(words[i:i + 4]) for i in range(0, len(words), 4)] or [txt]
        total_chars = sum(len(c) for c in chunks) or 1
        local_t = t_cursor
        for c_i, ch in enumerate(chunks):
            c_dur = dur * (len(ch) / total_chars)
            subtitle_segs.append({
                "text": ch,
                "start": local_t,
                "end": local_t + c_dur + (pause if c_i == len(chunks) - 1 else 0.0),
                "is_hook": cl["is_hook"] and c_i == 0
            })
            local_t += c_dur

        t_cursor += dur
        if pause > 0:
            sil = os.path.join(work_dir, f"sil_{idx}.wav")
            subprocess.run(
                ["ffmpeg", "-y", "-threads", "2", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{pause:.2f}", sil],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            seg_files.append(sil)
            t_cursor += pause

    concat_txt = os.path.join(work_dir, "vo_list.txt")
    with open(concat_txt, "w", encoding="utf-8") as f:
        for sf in seg_files:
            f.write(f"file '{escape_ff_path(sf)}'\n")

    raw_wav = os.path.join(work_dir, "vo_raw.wav")
    final_wav = os.path.join(work_dir, "vo_final.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-threads", "2", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c", "copy", raw_wav],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-threads", "2", "-i", raw_wav,
            "-af", "highpass=f=80,acompressor=threshold=-18dB:ratio=2.3:attack=6:release=80,loudnorm=I=-14:TP=-1.5:LRA=11",
            "-ar", "44100", "-ac", "2", final_wav
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    for sf in seg_files:
        if os.path.exists(sf):
            os.remove(sf)
    if os.path.exists(raw_wav):
        os.remove(raw_wav)
    return final_wav, subtitle_segs


def _music_profile(mood: str, story_text: str = ""):
    """Choose a musical palette from mood and story keywords."""
    m = f"{mood or ''} {story_text or ''}".lower()
    if any(k in m for k in ("fun", "entertain", "playful", "comedy", "silly", "mischief", "goofy", "laugh")):
        return {
            "bpm": 112, "scale": [0, 2, 4, 7, 9],
            "progression": [[0, 4, 7], [7, 11, 14], [9, 12, 16], [5, 9, 12]],
            "pad": 0.050, "pluck": 0.090, "bass": 0.030, "minor": False
        }
    if any(k in m for k in ("suspense", "curious", "mystery", "surprise")):
        return {
            "bpm": 96, "scale": [0, 2, 3, 7, 9],
            "progression": [[0, 3, 7], [5, 8, 12], [3, 7, 10], [7, 10, 14]],
            "pad": 0.055, "pluck": 0.065, "bass": 0.038, "minor": True
        }
    if any(k in m for k in ("emotional", "heartwarm", "bond", "loyal", "friend")):
        return {
            "bpm": 84, "scale": [0, 2, 4, 7, 9],
            "progression": [[0, 4, 7], [9, 12, 16], [5, 9, 12], [7, 11, 14]],
            "pad": 0.060, "pluck": 0.075, "bass": 0.032, "minor": False
        }
    return {
        "bpm": 100, "scale": [0, 2, 4, 7, 9],
        "progression": [[0, 4, 7], [5, 9, 12], [7, 11, 14], [0, 4, 7]],
        "pad": 0.052, "pluck": 0.080, "bass": 0.030, "minor": False
    }


def build_dynamic_bgm(total_dur: float, voice_dur: float, mood: str, work_dir: str,
                      story_seed: str = "") -> str:
    """
    Compose an original, mood-matched instrumental bed for this episode.
    A stable story hash changes the arpeggio and melodic contour per episode.
    Uses Python's standard library only; no external music API or copyrighted track.
    """
    out_bgm = os.path.join(work_dir, "dynamic_bgm.wav")
    profile = _music_profile(mood, story_seed)
    seed = int(hashlib.sha256((story_seed + "|" + mood).encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)

    sample_rate = 22050
    count = max(1, int(total_dur * sample_rate))
    beat = 60.0 / profile["bpm"]
    chord_len = beat * 4
    scale = profile["scale"]
    melody = []
    for _ in range(max(1, int(total_dur / (beat * 0.5)) + 4)):
        degree = rng.choice([0, 1, 2, 3, 4, 2, 1])
        octave = rng.choice([0, 12, 12, 19])
        melody.append(scale[degree] + octave)

    progression = profile["progression"]
    pcm = array("h")
    two_pi = 2.0 * math.pi
    root_midi = 48 if profile["minor"] else 50

    for i in range(count):
        t = i / sample_rate
        chord_index = int(t / chord_len) % len(progression)
        chord_age = t % chord_len
        chord = progression[chord_index]
        # Gentle chord pad with a slow attack/release, giving the track a warm bed.
        attack = min(1.0, chord_age / 0.35)
        release = min(1.0, max(0.0, (chord_len - chord_age) / 0.45))
        pad_env = min(attack, release)
        pad = 0.0
        for j, semitone in enumerate(chord):
            midi = root_midi + semitone
            freq = 440.0 * (2.0 ** ((midi - 69) / 12.0))
            pad += math.sin(two_pi * freq * t + j * 0.17) * 0.62
            pad += math.sin(two_pi * freq * 2.002 * t + j * 0.31) * 0.12
        pad = (pad / max(1, len(chord))) * profile["pad"] * pad_env

        # Soft piano-like plucks: short decays and a per-episode melodic variation.
        step_len = beat * 0.5
        step = int(t / step_len)
        local_t = t - step * step_len
        note = melody[step % len(melody)]
        midi = root_midi + 12 + note
        freq = 440.0 * (2.0 ** ((midi - 69) / 12.0))
        pluck_env = math.exp(-local_t * (5.2 if profile["bpm"] > 100 else 4.0))
        pluck = (
            math.sin(two_pi * freq * local_t) * 0.78
            + math.sin(two_pi * freq * 2.01 * local_t) * 0.18
            + math.sin(two_pi * freq * 3.0 * local_t) * 0.05
        ) * profile["pluck"] * pluck_env

        # Subtle bass pulse anchors the rhythm without competing with narration.
        beat_phase = t % beat
        bass_env = math.exp(-beat_phase * 7.0)
        bass_freq = 55.0 if chord_index % 2 == 0 else 49.0
        bass = math.sin(two_pi * bass_freq * t) * profile["bass"] * bass_env

        # A gentle lift during the final payoff, then a smooth musical fade.
        lift = 1.0 + 0.16 * min(1.0, max(0.0, (t - voice_dur * 0.68) / max(0.5, voice_dur * 0.22)))
        fade_in = min(1.0, t / 0.35)
        fade_out = min(1.0, max(0.0, (total_dur - t) / 0.75))
        sample = max(-0.92, min(0.92, (pad + pluck + bass) * lift * fade_in * fade_out))
        pcm.append(int(sample * 32767))

    with wave.open(out_bgm, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return out_bgm




def download_open_licensed_animal_sounds(story_text: str, work_dir: str, max_sounds: int = 2) -> List[str]:
    """
    Fetch a small number of real animal vocalizations from Openverse.
    Only CC0/Public Domain recordings are accepted, so no extra API key or
    attribution workflow is required. Search/download failures are non-fatal:
    the original music and narration pipeline must still complete.
    """
    story = (story_text or "").lower()
    queries = []
    for tokens, query in ANIMAL_SOUND_SEARCH_MAP:
        if any(re.search(rf"\b{re.escape(token)}s?\b", story) for token in tokens):
            if query not in queries:
                queries.append(query)

    sound_files = []
    source_records = []
    headers = {
        "User-Agent": "FuroraHavenBot/1.0 (automated short-video audio sourcing)",
        "Accept": "application/json"
    }

    for query in queries:
        if len(sound_files) >= max_sounds:
            break
        try:
            response = requests.get(
                OPENVERSE_AUDIO_API,
                params={
                    "q": query,
                    "license": "cc0,pdm",
                    "license_type": "commercial",
                    "category": "sound_effect",
                    "length": "short",
                    "page_size": 20,
                    "mature": "false",
                    "filter_dead": "true"
                },
                headers=headers,
                timeout=18
            )
            response.raise_for_status()
            results = response.json().get("results", [])
            for item in results:
                if len(sound_files) >= max_sounds:
                    break
                if str(item.get("license", "")).lower() not in ("cc0", "pdm"):
                    continue
                media_url = str(item.get("url") or "").strip()
                if not media_url.startswith("https://"):
                    continue
                duration_ms = int(item.get("duration") or 0)
                if duration_ms and not 350 <= duration_ms <= 12000:
                    continue

                raw_path = os.path.join(work_dir, f"animal_source_{len(sound_files)}.bin")
                media = requests.get(
                    media_url,
                    headers={"User-Agent": headers["User-Agent"]},
                    timeout=25,
                    stream=True
                )
                media.raise_for_status()
                total_bytes = 0
                with open(raw_path, "wb") as handle:
                    for chunk in media.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        total_bytes += len(chunk)
                        if total_bytes > 12 * 1024 * 1024:
                            raise RuntimeError("Animal sound file exceeds 12 MB safety limit.")
                        handle.write(chunk)
                if total_bytes < 1024:
                    raise RuntimeError("Animal sound download was empty or incomplete.")

                wav_path = os.path.join(work_dir, f"animal_sound_{len(sound_files)}.wav")
                # Keep the real recording recognizable, remove sub-bass rumble,
                # and soften its ending so it sits naturally inside the scene.
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-threads", "2", "-i", raw_path,
                        "-t", "2.4",
                        "-af", "highpass=f=100,lowpass=f=9500,loudnorm=I=-20:TP=-3:LRA=7,afade=t=in:st=0:d=0.04,afade=t=out:st=1.75:d=0.60",
                        "-ar", "44100", "-ac", "2", wav_path
                    ],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
                os.remove(raw_path)
                if os.path.exists(wav_path) and os.path.getsize(wav_path) > 2048:
                    sound_files.append(wav_path)
                    source_records.append({
                        "title": item.get("title", ""),
                        "creator": item.get("creator", ""),
                        "license": item.get("license", ""),
                        "license_url": item.get("license_url", ""),
                        "source_url": item.get("foreign_landing_url", ""),
                        "query": query
                    })
                    break
        except Exception as exc:
            print(f"Animal sound lookup/download skipped for '{query}': {str(exc)[:240]}")
            continue

    if source_records:
        with open(os.path.join(work_dir, "animal_audio_sources.json"), "w", encoding="utf-8") as handle:
            json.dump(source_records, handle, ensure_ascii=False, indent=2)
    if not sound_files:
        print("No verified CC0/Public Domain animal vocalization was available; continuing with the original soundtrack.")
    return sound_files


def build_animal_sound_track(sound_files: List[str], total_dur: float, work_dir: str) -> str:
    """Place a few restrained animal vocalizations at story beats; never fake speech."""
    out_wav = os.path.join(work_dir, "animal_sound_track.wav")
    if not sound_files:
        subprocess.run(
            ["ffmpeg", "-y", "-threads", "2", "-f", "lavfi", "-i",
             "anullsrc=r=44100:cl=stereo", "-t", f"{total_dur:.2f}", out_wav],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return out_wav

    inputs = []
    filters = []
    labels = []
    # Sparse story accents: opening reaction, middle action, and payoff.
    # Each recording is used once; no repeated loop or human-style animal dialogue.
    cue_positions = (0.14, 0.42, 0.70)
    for idx, sound_path in enumerate(sound_files[:3]):
        inputs.extend(["-i", sound_path])
        start = total_dur * cue_positions[idx]
        delay_ms = int(max(0.8, min(start, max(0.8, total_dur - 2.5))) * 1000)
        label = f"animal{idx}"
        filters.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms},volume=0.88[{label}]")
        labels.append(f"[{label}]")

    filters.append(
        f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,"
        f"apad,atrim=duration={total_dur:.2f}[animal]"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-threads", "2", *inputs, "-filter_complex", ";".join(filters),
         "-map", "[animal]", "-ar", "44100", "-ac", "2", out_wav],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    return out_wav


def generate_character_dialogue(dialogue_text: str, total_dur: float, work_dir: str) -> str:
    """Render optional timed character voice lines from the Character Dialogue sheet column.
    Format: MM:SS|speaker|short line. This is voice acting, not lip-sync."""
    out_wav = os.path.join(work_dir, "character_dialogue.wav")
    entries = []
    for raw in (dialogue_text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split("|", 2)]
        if len(parts) != 3:
            raise ValueError("Character Dialogue format: MM:SS|speaker|short line.")
        stamp, speaker, words = parts
        match = re.fullmatch(r"(\d{1,2}):([0-5]\d)", stamp)
        if not match or not speaker or not words:
            raise ValueError(f"Invalid Character Dialogue entry: {line[:100]}")
        start = int(match.group(1)) * 60 + int(match.group(2))
        if start < total_dur:
            entries.append((start, speaker.lower(), words))
    if len(entries) > 6:
        raise ValueError("Use no more than 6 short character dialogue lines per Short.")
    if not entries:
        subprocess.run(["ffmpeg", "-y", "-threads", "2", "-f", "lavfi", "-i",
                        "anullsrc=r=44100:cl=stereo", "-t", f"{total_dur:.2f}", out_wav],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return out_wav
    inputs, filters = [], []
    for idx, (start, speaker, words) in enumerate(entries):
        if any(k in speaker for k in ("cat", "kitten", "feline")):
            voice = "en-US-AnaNeural"
        elif any(k in speaker for k in ("dog", "puppy", "pup")):
            voice = "en-US-GuyNeural"
        else:
            voice = "en-US-JennyNeural"
        mp3 = os.path.join(work_dir, f"character_{idx}.mp3")
        wav = os.path.join(work_dir, f"character_{idx}.wav")
        asyncio.run(edge_tts.Communicate(text=words, voice=voice, rate="+0%", pitch="+2Hz").save(mp3))
        subprocess.run(["ffmpeg", "-y", "-threads", "2", "-i", mp3, "-ar", "44100", "-ac", "2", wav],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.path.exists(mp3):
            os.remove(mp3)
        inputs.extend(["-i", wav])
        delay = int(start * 1000)
        filters.append(f"[{idx}:a]adelay={delay}|{delay},volume=0.95[d{idx}]")
    labels = "".join(f"[d{i}]" for i in range(len(entries)))
    filters.append(f"{labels}amix=inputs={len(entries)}:duration=longest:normalize=0,apad,atrim=duration={total_dur:.2f}[dlg]")
    subprocess.run(["ffmpeg", "-y", "-threads", "2", *inputs, "-filter_complex", ";".join(filters),
                    "-map", "[dlg]", "-ar", "44100", "-ac", "2", out_wav],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_wav


def load_clean_logo_image(icon_only: bool = False) -> Image.Image:
    """
    Load the complete Furora Haven logo (including its wordmark).
    The old icon-only crop is intentionally disabled: the outro must show the
    complete logo and the exact Furora Haven brand name.
    """
    for cand in LOGO_FILE_CANDIDATES:
        if os.path.exists(cand):
            raw = Image.open(cand).convert("RGBA")
            w, h = raw.size
            px = raw.load()
            visited = set()
            stack = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
            samples = [px[x, y][:3] for x, y in stack]
            bg_r = sum(c[0] for c in samples) // 4
            bg_g = sum(c[1] for c in samples) // 4
            bg_b = sum(c[2] for c in samples) // 4

            def is_bg(r: int, g: int, b: int) -> bool:
                # Only remove near-white background pixels connected to the edges.
                return min(r, g, b) > 225 and (max(r, g, b) - min(r, g, b)) < 35

            while stack:
                cx, cy = stack.pop()
                if (cx, cy) in visited or cx < 0 or cy < 0 or cx >= w or cy >= h:
                    continue
                visited.add((cx, cy))
                r, g, b, a = px[cx, cy]
                if is_bg(r, g, b):
                    px[cx, cy] = (r, g, b, 0)
                    stack.extend(((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)))

            # Slightly soften the cutout edge without erasing the logo details.
            alpha = raw.getchannel("A").filter(ImageFilter.GaussianBlur(radius=0.7))
            raw.putalpha(alpha)
            bbox = raw.getbbox()
            if bbox:
                return raw.crop(bbox)
    raise FileNotFoundError("Furora Haven logo not found. Add logo.webp (preferred) or logo.png/logo.jpg.")


def create_corner_badge_png(base_logo: Image.Image, work_dir: str) -> str:
    out_badge = os.path.join(work_dir, "corner_badge.png")
    bw, bh = 315, 76
    canvas = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        [2, 2, bw - 2, bh - 2],
        radius=38,
        fill=(12, 26, 48, 215),
        outline=(250, 204, 21, 230),
        width=3
    )
    icon = base_logo.resize((54, 54), Image.Resampling.LANCZOS)
    canvas.paste(icon, (14, 11), icon)
    fnt = find_font(24)
    draw.text((76, 23), "FURORA HAVEN", font=fnt, fill=(255, 255, 255, 255))
    canvas.save(out_badge, "PNG")
    return out_badge


def simplify_query_keyword(kw: str) -> str:
    words = re.findall(r"[a-zA-Z]+", kw.lower())
    stop = {
        "the", "a", "an", "in", "on", "at", "with", "and", "or", "of", "to",
        "into", "warm", "glow", "room", "floor", "bench", "ocean", "coast",
        "empty", "quiet", "forest", "morning", "garden", "park", "breeze"
    }
    filtered = [
        w for w in words
        if w not in stop and w not in STRICT_BANNED_WORDS and w not in SOFT_SANITIZE_MAP
    ]
    return " ".join(filtered[:4]) if filtered else "cute animal"


def extract_story_animal_keywords(script: str, title: str) -> List[str]:
    """Return up to two explicit animal search phrases from the queued story."""
    text = f"{title} {script}".lower()
    animal_map = [
        # Broad species coverage; this is a discovery list, not a fixed channel roster.
        ("golden retriever", "golden retriever"), ("labrador", "labrador dog"),
        ("puppy", "puppy"), ("dog", "dog"), ("kitten", "kitten"), ("cat", "cat"),
        ("red panda", "red panda"), ("elephant", "elephant"), ("lion", "lion"), ("tiger", "tiger"),
        ("leopard", "leopard"), ("cheetah", "cheetah"), ("jaguar", "jaguar"), ("bear", "bear"),
        ("polar bear", "polar bear"), ("panda", "panda"), ("monkey", "monkey"), ("gorilla", "gorilla"),
        ("chimpanzee", "chimpanzee"), ("orangutan", "orangutan"), ("lemur", "lemur"),
        ("crow", "crow"), ("raven", "raven"), ("seagull", "seagull"), ("eagle", "eagle"),
        ("owl", "owl"), ("parrot", "parrot"), ("penguin", "penguin"), ("flamingo", "flamingo"),
        ("peacock", "peacock"), ("duckling", "duckling"), ("duck", "duck"), ("goose", "goose"),
        ("swan", "swan"), ("chicken", "chicken"), ("turkey", "turkey"), ("hummingbird", "hummingbird"),
        ("bunny", "rabbit"), ("rabbit", "rabbit"), ("horse", "horse"), ("zebra", "zebra"),
        ("giraffe", "giraffe"), ("deer", "deer"), ("moose", "moose"), ("elk", "elk"),
        ("fox", "fox"), ("wolf", "wolf"), ("coyote", "coyote"), ("squirrel", "squirrel"),
        ("otter", "otter"), ("hedgehog", "hedgehog"), ("hamster", "hamster"), ("guinea pig", "guinea pig"),
        ("ferret", "ferret"), ("raccoon", "raccoon"), ("skunk", "skunk"), ("beaver", "beaver"),
        ("capybara", "capybara"), ("meerkat", "meerkat"), ("kangaroo", "kangaroo"), ("koala", "koala"),
        ("sloth", "sloth"), ("armadillo", "armadillo"), ("opossum", "opossum"), ("badger", "badger"),
        ("turtle", "turtle"), ("tortoise", "tortoise"), ("frog", "frog"), ("toad", "toad"),
        ("lizard", "lizard"), ("gecko", "gecko"), ("snake", "snake"), ("chameleon", "chameleon"),
        ("spider", "spider"), ("butterfly", "butterfly"), ("bee", "bee"), ("ladybug", "ladybug"),
        ("octopus", "octopus"), ("dolphin", "dolphin"), ("whale", "whale"), ("shark", "shark"),
        ("fish", "fish"), ("seal", "seal"), ("sea lion", "sea lion"), ("walrus", "walrus"),
        ("crab", "crab"), ("lobster", "lobster"), ("penguin", "penguin"), ("bird", "bird")
    ]
    found = []
    for token, query in animal_map:
        match = re.search(rf"\b{re.escape(token)}s?\b", text)
        if match and query not in [item[1] for item in found]:
            found.append((match.start(), query))
    # Preserve the order animals are introduced in the approved story.
    found.sort(key=lambda item: item[0])
    return [query for _, query in found[:3]]


def extract_hook_visual_queries(script_context: str, keywords: str) -> List[str]:
    """
    Build action-led Pixabay searches from the opening story beat.
    The first shot is searched independently from the broad supporting animal shots.
    """
    opening_sentences = [
        s.strip() for s in re.split(r"(?<=[.!?])\s+", script_context or "") if s.strip()
    ][:2]
    opening = " ".join(opening_sentences).lower()
    animals = extract_story_animal_keywords(script_context, keywords)
    animal = animals[0] if animals else simplify_query_keyword(keywords.split(",")[0] if keywords else "cute animal")

    action_map = [
        ((r"\b(jump|jumps|jumping|leap|leaps|leaping|hop|hops|hopping)\b",), "jumping"),
        ((r"\b(run|runs|running|dash|dashes|dashing|race|races|racing|chase|chases|chasing)\b",), "running"),
        ((r"\b(splash|splashes|splashing|puddle|puddles|swim|swims|swimming)\b",), "splashing in water"),
        ((r"\b(carry|carries|carrying|hold|holds|holding|deliver|delivers|delivering|fetch|fetches|fetching)\b",), "carrying an object"),
        ((r"\b(spin|spins|spinning|twirl|twirls|twirling|dance|dances|dancing)\b",), "spinning"),
        ((r"\b(slide|slides|sliding|slip|slips|slipping)\b",), "sliding"),
        ((r"\b(roll|rolls|rolling)\b",), "rolling"),
        ((r"\b(peek|peeks|peeking|pop|pops|popping|emerge|emerges|emerging)\b",), "peeking out"),
        ((r"\b(tap|taps|tapping|paw|paws|pawing|nudge|nudges|nudging|push|pushes|pushing)\b",), "pawing and nudging"),
        ((r"\b(catch|catches|catching|snatch|snatches|snatching)\b",), "catching an object"),
        ((r"\b(flap|flaps|flapping|flutter|flutters|fluttering|fly|flies|flying)\b",), "flapping wings"),
        ((r"\b(bow|bows|bowing|stretch|stretches|stretching)\b",), "stretching"),
    ]

    actions = []
    for patterns, query_action in action_map:
        if any(re.search(pattern, opening) for pattern in patterns):
            actions.append(query_action)

    queries = []
    for action in actions[:2]:
        q = f"{animal} {action}".strip()
        if q not in queries:
            queries.append(q)

    # If the opening uses an unusual action not covered above, retain its own
    # concrete opening words instead of falling back to generic puppy/kitten searches.
    if not queries and opening:
        opening_terms = simplify_query_keyword(opening)
        q = f"{animal} {opening_terms}".strip()
        if q not in queries:
            queries.append(q[:90])

    return queries


def extract_story_beat_queries(script_context: str, keywords: str) -> List[str]:
    """Build short, searchable animal/action phrases from each locked story beat.

    Pixabay indexes tags rather than narrative prose. Keep the story immutable,
    but translate its visible actions into compact search phrases and include
    both animals when a beat explicitly describes an interaction.
    """
    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+", script_context or "") if x.strip()]
    queries = []
    previous_animals = []
    patterns = [
        (r"\b(help|helps|helping|rescue|rescues|rescuing|guide|guides|guiding|lead|leads|leading)\b", "helping"),
        (r"\b(climb|climbs|climbing|stairs|staircase|steps)\b", "climbing stairs"),
        (r"\b(nudge|nudges|nudging|paw|pawing|push|pushing|tap|tapping)\b", "nudging"),
        (r"\b(cuddle|cuddling|snuggle|snuggling|hug|hugging)\b", "cuddling"),
        (r"\b(play|plays|playing|chase|chasing|follow|following)\b", "playing together"),
        (r"\b(jump|jumping|leap|leaping|hop|hopping)\b", "jumping"),
        (r"\b(run|running|dash|dashing)\b", "running"),
        (r"\b(splash|splashing|swim|swimming|puddle)\b", "splashing water"),
        (r"\b(carry|carrying|deliver|delivering|fetch|fetching)\b", "carrying"),
        (r"\b(harvest|harvests|harvesting|pick|picks|picked|picking|collect|collects|collected|collecting)\b", "foraging"),
        (r"\b(eat|eats|eating|feed|feeds|feeding)\b", "eating"),
        (r"\b(groom|grooms|grooming|lick|licking|clean)\b", "grooming"),
        (r"\b(look|looks|looking|watch|watches|watching|stare|staring)\b", "looking around"),
        (r"\b(peek|peeking|hide|hiding|emerge|emerging)\b", "peeking"),
        (r"\b(flap|flapping|flutter|fluttering|fly|flying)\b", "flying"),
        (r"\b(rest|resting|sleep|sleeping|lie|lying)\b", "resting together"),
    ]
    for sentence in sentences[1:]:
        lower = sentence.lower()
        action = next((label for pattern, label in patterns if re.search(pattern, lower)), "")
        animals = extract_story_animal_keywords(sentence, "")
        if animals:
            previous_animals = animals[:2]
        elif re.search(r"\b(they|them|both|the pair|the two)\b", lower) and previous_animals:
            # Resolve simple plural references to the animals introduced in the
            # immediately preceding beat; do not invent a new story subject.
            animals = previous_animals
        else:
            animals = extract_story_animal_keywords(script_context, keywords)[:1]
        if not animals:
            continue
        # Interaction beats search the animal pair first; single-animal beats
        # retain their own subject instead of being assigned to the first animal.
        subject = " ".join(animals[:2])
        if len(animals) >= 2:
            queries.append(f"{subject} {action or 'together'}".strip())
            queries.append(f"{subject} interaction")
            queries.append(f"{subject} friendship")
        else:
            queries.append(f"{subject} {action or simplify_query_keyword(sentence)}".strip())
        # Add a compact location/object phrase only when it is explicit in the beat.
        context_terms = []
        for pattern, label in [
            (r"\b(stairs|staircase|steps|porch)\b", "stairs"),
            (r"\b(door|doorway|gate)\b", "door"),
            (r"\b(pond|lake|river|water)\b", "water"),
            (r"\b(ball|toy|stick|leaf|flower)\b", "toy"),
        ]:
            if re.search(pattern, lower):
                context_terms.append(label)
        if context_terms:
            queries.append(f"{subject} {' '.join(context_terms)}")
        if len(queries) >= 12:
            break
    return list(dict.fromkeys(q[:90] for q in queries if q.strip()))[:12]



def _extract_clip_frame_data(clip_path: str, timestamp: float, work_dir: str, label: str) -> Dict:
    """Extract a small JPEG frame for Gemini Vision without changing the source clip."""
    frame_path = os.path.join(work_dir, "vision_" + label + ".jpg")
    subprocess.run(
        ["ffmpeg", "-y", "-threads", "1", "-ss", format(timestamp, ".2f"), "-i", clip_path,
         "-frames:v", "1", "-vf", "scale=640:-2", "-q:v", "5", frame_path],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    with open(frame_path, "rb") as handle:
        encoded = base64.b64encode(handle.read()).decode("ascii")
    os.remove(frame_path)
    return {"mime_type": "image/jpeg", "data": encoded}


def _gemini_visual_score_clip(clip_path: str, story_context: str, work_dir: str, clip_index: int) -> Dict:
    """Score sampled frames against the story; search tags are not visual proof."""
    api_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_AI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("Gemini Vision API key is not configured.")
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", clip_path],
        capture_output=True, text=True, check=True
    )
    duration = max(0.5, float(probe.stdout.strip()))
    frames = [
        _extract_clip_frame_data(clip_path, min(duration * 0.25, duration - 0.1), work_dir, str(clip_index) + "_a"),
        _extract_clip_frame_data(clip_path, min(duration * 0.70, duration - 0.1), work_dir, str(clip_index) + "_b")
    ]
    prompt = (
        "You are a strict visual evidence reviewer for Furora Haven. The approved story below is LOCKED and IMMUTABLE. "
        "Inspect the two sampled frames and decide whether this live-action clip visibly supports a real visual beat in the story. "
        "A clip may support a beat when the same canonical animal species is clearly visible performing the same broad, "
        "species-plausible action described by that beat. Do not demand an exact breed, coat marking, individual identity, "
        "camera angle, or incidental background unless the story explicitly makes that detail essential. "
        "Do NOT accept species-only footage when the story beat requires a distinct action; do NOT invent props, contact, "
        "rescue, cause-and-effect, emotion, identity, or events hidden between sampled frames. "
        "For example, a dog visibly running may support a dog-running beat, but cannot support a story beat about carrying "
        "a ball or rescuing another animal when those actions are not visible. If no explicit beat is supported, reject it. "
        "Identify canonical species, visible action, setting, visual quality, and live-action authenticity. "
        "Score 85-100 for clear footage visibly supporting a beat; 70-84 for a partial but genuinely relevant beat; "
        "below 70 for species-only or unrelated footage. Also judge subject visibility: reject a dark silhouette, "
        "underexposed animal, tiny/obscured subject, or footage where the face, body, or action cannot be read clearly. "
        "Reject CGI/cartoon/toy/illustration, visible text/watermarks, severe blur, unsafe or unsuitable footage. "
        "Return ONLY JSON with: score integer 0-100, story_match boolean, story_beat integer (0-based sentence/beat "
        "index from the locked story, or -1 if no match), story_match_reason string, species string, visible_action "
        "string, setting string, visual_quality string, reason string.\nLOCKED APPROVED STORY (do not rewrite):\n"
        + story_context[:1400]
    )
    parts = [{"text": prompt}]
    for frame in frames:
        parts.append({"inline_data": frame})
    # Low-resource, sequential model fallback. Pace requests to stay below common
    # free-tier RPM limits; never fan out parallel calls for one clip.
    visual_models = (
        "gemini-3.5-flash-lite",  # primary
        "gemini-3.8-flash",       # fallback 1
        "gemini-3.1-flash-lite",  # fallback 2
    )
    model_errors = []
    payload = None
    global _GEMINI_VISION_LAST_REQUEST_AT
    for model_name in visual_models:
        for attempt in range(2):
            try:
                remaining = (VISUAL_SEARCH_DEADLINE - time.monotonic()) if VISUAL_SEARCH_DEADLINE else 30
                if remaining <= 3:
                    raise RuntimeError("Visual search time budget exhausted before Gemini review.")
                # A six-second minimum gap caps this worker at roughly 10 requests/minute.
                gap = 6.0 - (time.monotonic() - _GEMINI_VISION_LAST_REQUEST_AT)
                if gap > 0:
                    if remaining <= gap + 3:
                        raise RuntimeError("Visual search time budget exhausted while pacing Gemini requests.")
                    time.sleep(gap)
                remaining = (VISUAL_SEARCH_DEADLINE - time.monotonic()) if VISUAL_SEARCH_DEADLINE else 30
                if remaining <= 3:
                    raise RuntimeError("Visual search time budget exhausted before Gemini request.")
                request_timeout = max(3, min(12, int(remaining)))
                _GEMINI_VISION_LAST_REQUEST_AT = time.monotonic()
                response = requests.post(
                    "https://generativelanguage.googleapis.com/v1beta/models/" +
                    model_name + ":generateContent",
                    params={"key": api_key},
                    json={"contents": [{"parts": parts}],
                          "generationConfig": {"responseMimeType": "application/json"}},
                    timeout=request_timeout
                )
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict) or not payload.get("candidates"):
                    raise ValueError("Gemini returned no candidates.")
                break
            except (requests.Timeout, requests.ConnectionError) as exc:
                model_errors.append(model_name + ": " + str(exc)[:160])
                break
            except requests.HTTPError as exc:
                response = exc.response
                status = response.status_code if response is not None else 0
                model_errors.append(model_name + " HTTP " + str(status) + ": " + str(exc)[:160])
                # Retry a rate-limited model once only when the server supplies a short
                # Retry-After value and the bounded visual-search budget can accommodate it.
                if status == 429 and attempt == 0 and response is not None:
                    try:
                        retry_after = float(response.headers.get("Retry-After", ""))
                    except (TypeError, ValueError):
                        retry_after = 0
                    remaining = (VISUAL_SEARCH_DEADLINE - time.monotonic()) if VISUAL_SEARCH_DEADLINE else 30
                    if 0 < retry_after <= 6 and remaining > retry_after + 4:
                        time.sleep(retry_after)
                        continue
                # Try the next configured model for quota or transient server errors.
                if status not in (400, 401, 403, 404, 408, 429, 500, 502, 503, 504):
                    raise
                break
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                model_errors.append(model_name + " invalid response: " + str(exc)[:160])
                break
        if payload is not None:
            break
    if payload is None:
        raise RuntimeError("All configured Gemini Vision models failed sequentially: " +
                           " | ".join(model_errors)[:900])
    result = json.loads(payload["candidates"][0]["content"]["parts"][0]["text"])
    score = int(result.get("score", 0))
    if not 0 <= score <= 100:
        raise ValueError("Gemini Vision returned an invalid visual score.")
    story_match = result.get("story_match") is True
    try:
        story_beat = int(result.get("story_beat", -1))
    except (TypeError, ValueError):
        story_beat = -1
    return {
        "score": score,
        "story_match": story_match,
        "story_beat": story_beat,
        "story_match_reason": str(result.get("story_match_reason", ""))[:180],
        "species": str(result.get("species", ""))[:80],
        "visible_action": str(result.get("visible_action", ""))[:160],
        "setting": str(result.get("setting", ""))[:100],
        "visual_quality": str(result.get("visual_quality", ""))[:120],
        "reason": str(result.get("reason", ""))[:180]
    }


_GEMINI_VISION_LAST_REQUEST_AT = 0.0


VERIFIED_CLIP_METADATA: Dict[str, Dict] = {}


def rank_story_clips_by_visual_match(clips: List[str], story_context: str, work_dir: str,
                                     minimum_score: int = MIN_VISUAL_MATCH_SCORE) -> List[str]:
    """Fail-closed Gemini Vision review: only visibly relevant live-action clips survive."""
    api_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_AI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("Visual Quality Gate: Gemini Vision key missing; unreviewed footage is not accepted.")
    scored = []
    for index, clip in enumerate(clips):
        try:
            if VISUAL_SEARCH_DEADLINE and time.monotonic() >= VISUAL_SEARCH_DEADLINE:
                print("Visual search budget exhausted; rejecting unreviewed footage rather than bypassing the visual gate.")
                try:
                    os.remove(clip)
                except OSError:
                    pass
                continue
            verdict = _gemini_visual_score_clip(clip, story_context, work_dir, index)
            print("Visual AI review: " + os.path.basename(clip) + " score=" + str(verdict["score"]) +
                  " species=" + verdict["species"] + " action=" + verdict["visible_action"] +
                  " reason=" + verdict["reason"])
            if verdict["score"] >= minimum_score and verdict["story_match"] and verdict["story_beat"] >= 0 and verdict["species"].strip() and verdict["visible_action"].strip():
                VERIFIED_CLIP_METADATA[os.path.abspath(clip)] = verdict
                scored.append((verdict["score"], clip))
            else:
                print("Visual AI rejected candidate: " + os.path.basename(clip))
                try:
                    os.remove(clip)
                except OSError:
                    pass
        except Exception as exc:
            print("Visual AI review failed; rejecting candidate " + os.path.basename(clip) + ": " + str(exc)[:220])
            try:
                os.remove(clip)
            except OSError:
                pass
    scored.sort(key=lambda item: item[0], reverse=True)
    return [clip for _, clip in scored]


TARGET_STORY_SPECIES: List[str] = []
REQUIRED_STORY_SPECIES: List[str] = []
VISUAL_SEARCH_DEADLINE = None


def _canonical_species(species_name: str) -> str:
    value = re.sub(r"[^a-z ]+", " ", (species_name or "").lower()).strip()
    aliases = [
        (("golden retriever", "labrador", "puppy", "canine", "dog"), "dog"),
        (("kitten", "feline", "cat"), "cat"), (("red panda",), "red panda"),
        (("panda",), "panda"), (("crow",), "crow"), (("seagull",), "seagull"),
        (("eagle",), "eagle"), (("owl",), "owl"), (("parrot",), "parrot"),
        (("duck",), "duck"), (("rabbit", "bunny", "hare"), "rabbit"),
        (("horse", "pony"), "horse"), (("deer", "fawn"), "deer"),
        (("elephant",), "elephant"), (("lion",), "lion"), (("tiger",), "tiger"),
        (("monkey",), "monkey"), (("octopus",), "octopus"), (("dolphin",), "dolphin"),
        (("whale",), "whale"), (("turtle", "tortoise"), "turtle"),
        (("fish", "koi"), "fish"), (("seal",), "seal"), (("crab",), "crab"),
        (("otter",), "otter"), (("fox",), "fox"), (("squirrel",), "squirrel"),
        (("bird",), "bird"), (("frog",), "frog"), (("snake",), "snake"),
        (("spider",), "spider"), (("butterfly",), "butterfly"), (("bee",), "bee"),
        (("raccoon",), "raccoon"), (("capybara",), "capybara"), (("meerkat",), "meerkat")
    ]
    for names, canonical in aliases:
        if any(name in value for name in names):
            return canonical
    return value.split()[0] if value else ""



# Durable scene-level visual archive. Uses exact SHA-256 plus frame difference hashes.
def ensure_visual_fingerprint_sheet(spreadsheet):
    try:
        ws = spreadsheet.worksheet("Furora_Visual_Fingerprints")
    except Exception:
        ws = spreadsheet.add_worksheet(title="Furora_Visual_Fingerprints", rows=2000, cols=7)
        ws.append_row(["Story ID", "Asset Type", "SHA256", "Frame dHash", "Sample Time (s)", "Created At UTC", "Source"])
    if not ws.row_values(1):
        ws.append_row(["Story ID", "Asset Type", "SHA256", "Frame dHash", "Sample Time (s)", "Created At UTC", "Source"])
    return ws


def load_visual_fingerprints(ws):
    rows = ws.get_all_values()
    headers = rows[0] if rows else []
    idx = {str(v).strip(): i for i, v in enumerate(headers)}
    found = []
    for row in rows[1:]:
        try:
            found.append({"sha256": row[idx["SHA256"]], "dhash": row[idx["Frame dHash"]]})
        except (KeyError, IndexError):
            continue
    return found


def _frame_dhash(video_path: str, second: float) -> str:
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(max(0.0, second)), "-i", video_path,
         "-frames:v", "1", "-vf", "scale=9:8:flags=area", "-f", "image2pipe", "-vcodec", "png", "-"],
        capture_output=True, check=True
    )
    from io import BytesIO
    with Image.open(BytesIO(proc.stdout)) as im:
        gray = im.convert("L")
        # Pillow 12+ deprecates getdata(); retain compatibility with older runners.
        flat = gray.get_flattened_data() if hasattr(gray, "get_flattened_data") else gray.getdata()
        pixels = list(flat)
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (1 if pixels[y * 9 + x] > pixels[y * 9 + x + 1] else 0)
    return format(bits, "016x")


def fingerprint_video_clip(path: str) -> Dict[str, object]:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True, check=True
    )
    duration = max(0.2, float(probe.stdout.strip()))
    sample_times = sorted(set(round(min(duration - 0.1, max(0.0, duration * p)), 2) for p in (0.2, 0.5, 0.8)))
    frames = [{"dhash": _frame_dhash(path, t), "sample_time": str(t)} for t in sample_times]
    return {"sha256": digest.hexdigest(), "frames": frames}


def _hash_distance(left: str, right: str) -> int:
    try:
        return (int(left, 16) ^ int(right, 16)).bit_count()
    except (TypeError, ValueError):
        return 64


def is_duplicate_fingerprint(candidate: Dict[str, object], existing: List[Dict[str, object]]) -> bool:
    """Reject exact files, or near-matches only when at least 2 sampled frames match the same source clip."""
    candidate_sha = str(candidate.get("sha256", ""))
    if candidate_sha and any(candidate_sha == str(item.get("sha256", "")) for item in existing):
        return True
    candidate_frames = [str(frame.get("dhash", "")) for frame in candidate.get("frames", []) if frame.get("dhash")]
    if len(candidate_frames) < 2:
        return False
    groups: Dict[str, List[str]] = {}
    for item in existing:
        sha = str(item.get("sha256", ""))
        dhash = str(item.get("dhash", ""))
        if sha and dhash:
            groups.setdefault(sha, []).append(dhash)
    for hashes in groups.values():
        matches = sum(1 for frame_hash in candidate_frames if any(_hash_distance(frame_hash, old_hash) <= 5 for old_hash in hashes))
        if matches >= 2:
            return True
    return False


def save_video_fingerprints(ws, story_id: str, clips: List[str], rendered_video: str):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
    records = []
    for clip in clips:
        fp = fingerprint_video_clip(clip)
        clip_key = os.path.abspath(clip)
        visual_meta = VERIFIED_CLIP_METADATA.get(clip_key, {})
        source_meta = FOOTAGE_SOURCE_METADATA.get(clip_key, {})
        if visual_meta.get("visual_type") == "image_motion":
            source_label = (
                "IMAGE_MOTION_SCENE | " + str(source_meta.get("title", visual_meta.get("source_image", "")))[:120] +
                " | " + str(source_meta.get("license", ""))[:60] +
                " | " + str(source_meta.get("page_url", ""))[:240]
            )
            asset_type = "IMAGE_MOTION_SCENE"
        else:
            source_label = "SOURCE_CLIP | " + os.path.basename(clip)
            asset_type = "SOURCE_CLIP"
        for frame in fp["frames"]:
            records.append([story_id, asset_type, fp["sha256"], frame["dhash"], frame["sample_time"], stamp, source_label])
    final_fp = fingerprint_video_clip(rendered_video)
    for frame in final_fp["frames"]:
        records.append([story_id, "RENDERED_VIDEO", final_fp["sha256"], frame["dhash"], frame["sample_time"], stamp, "final-short.mp4"])
    if records:
        ws.append_rows(records, value_input_option="RAW")


def _probe_video_duration(video_path: str) -> float:
    """Read source duration without loading video bytes into memory."""
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", video_path],
        capture_output=True, text=True, timeout=30, check=True
    )
    try:
        duration = float(probe.stdout.strip())
    except (TypeError, ValueError):
        raise RuntimeError("source video duration could not be read")
    if not math.isfinite(duration) or duration < 1.0:
        raise RuntimeError("source video duration is invalid or too short")
    return duration


def _plan_source_segments(duration: float, max_segments: int = 3) -> List[Tuple[float, float]]:
    """Plan bounded, non-overlapping cuts; short sources remain usable as one shot."""
    if not math.isfinite(duration) or duration < 1.0:
        raise ValueError("source duration must be at least one second")
    if not isinstance(max_segments, int) or max_segments < 1:
        raise ValueError("max_segments must be a positive integer")
    count = min(max_segments, max(1, int(duration // 3.5)))
    segment_duration = min(5.8, duration / count)
    return [(index * (duration / count), segment_duration) for index in range(count)]


def _source_enhancement_filter(video_path: str) -> str:
    """Return conservative, resolution-aware filters for low-resolution source footage.

    This is conventional FFmpeg restoration/upscaling, not AI super-resolution:
    it cannot recreate detail absent from a 360p source. Keep the treatment mild
    to avoid changing animal markings, eyes, or natural motion.
    """
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "json", video_path],
        capture_output=True, text=True, check=True
    )
    streams = json.loads(probe.stdout).get("streams", [])
    if not streams:
        raise RuntimeError("Video enhancement could not detect source dimensions.")
    width = int(streams[0].get("width", 0) or 0)
    height = int(streams[0].get("height", 0) or 0)
    if width < 1 or height < 1:
        raise RuntimeError("Video enhancement received invalid source dimensions.")
    if max(width, height) <= 720:
        return "hqdn3d=1.2:1.0:3.0:2.4,unsharp=5:5:0.35:3:3:0.15"
    return "null"

def _extract_vertical_segments(raw_path: str, output_prefix: str,
                               max_segments: int = 3) -> List[str]:
    """Create up to three non-overlapping vertical shots from one downloaded source."""
    duration = _probe_video_duration(raw_path)
    plan = _plan_source_segments(duration, max_segments)
    outputs = []
    vf = (
        _source_enhancement_filter(raw_path) +
        ",scale=1188:2112:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1080:1920,eq=contrast=1.03:saturation=1.04:brightness=0.002"
    )
    for index, (start, segment_duration) in enumerate(plan):
        out = f"{output_prefix}_part_{index + 1}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-threads", "2", "-ss", f"{start:.3f}",
             "-i", raw_path, "-t", f"{segment_duration:.3f}", "-vf", vf,
             "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-pix_fmt", "yuv420p", "-r", str(FPS), out],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=180
        )
        if not os.path.exists(out) or os.path.getsize(out) < 20 * 1024:
            raise RuntimeError("processed segment failed output check")
        outputs.append(out)
    return outputs




FOOTAGE_SOURCE_METADATA: Dict[str, Dict[str, str]] = {}


def _commons_license_is_reuse_safe(extmetadata: Dict) -> bool:
    """Only accept CC0/public-domain media; avoid attribution and derivative-license risk."""
    item = extmetadata.get("LicenseShortName", {})
    label = str(item.get("value", "") if isinstance(item, dict) else item).strip().lower()
    return (
        label in {"cc0", "cc0 1.0", "public domain", "pd"} or
        label.startswith("pd-") or
        label.startswith("public domain")
    )


_COMMONS_LAST_REQUEST_AT = 0.0


def _commons_api_get(params: Dict) -> requests.Response:
    """Use the Commons API politely and recover from transient 429 throttling."""
    global _COMMONS_LAST_REQUEST_AT
    endpoint = "https://commons.wikimedia.org/w/api.php"
    headers = {
        "User-Agent": "FuroraHavenBot/1.1 (Wikimedia Commons API; contact: motiurinfo67@gmail.com)",
        "Api-User-Agent": "FuroraHavenBot/1.1 (automated media sourcing)"
    }
    last_error = None
    for attempt in range(3):
        gap = 2.5 - (time.monotonic() - _COMMONS_LAST_REQUEST_AT)
        if gap > 0:
            time.sleep(gap)
        try:
            response = requests.get(endpoint, params=params, timeout=(8, 18), headers=headers)
            _COMMONS_LAST_REQUEST_AT = time.monotonic()
            if response.status_code != 429:
                response.raise_for_status()
                return response
            last_error = requests.HTTPError("Wikimedia Commons API rate-limited the request (HTTP 429).",
                                            response=response)
            if attempt >= 2:
                break
            retry_header = response.headers.get("Retry-After", "")
            try:
                retry_seconds = float(retry_header)
            except (TypeError, ValueError):
                retry_seconds = 0.0
            # Honor the server's instruction; otherwise use bounded exponential backoff.
            wait_seconds = min(30.0, max(retry_seconds, 3.0 * (2 ** attempt)))
            if VISUAL_SEARCH_DEADLINE and time.monotonic() + wait_seconds + 5 >= VISUAL_SEARCH_DEADLINE:
                break
            print("Wikimedia Commons API rate limit (429); waiting " +
                  str(round(wait_seconds, 1)) + "s before retry " + str(attempt + 2) + "/3.")
            time.sleep(wait_seconds)
        except (requests.Timeout, requests.ConnectionError, requests.HTTPError) as exc:
            last_error = exc
            response = getattr(exc, "response", None)
            status = response.status_code if response is not None else 0
            if status != 429 or attempt >= 2:
                raise
    if last_error:
        raise last_error
    raise RuntimeError("Wikimedia Commons API request stopped before a successful response.")


def _commons_search_video_files(query: str, limit: int = 8) -> List[Dict]:
    """Find Commons video files and return only files with CC0/public-domain metadata."""
    params = {
        "action": "query", "format": "json", "formatversion": "2",
        "generator": "search", "gsrnamespace": "6", "maxlag": "5",
        "gsrsearch": "filetype:video " + query,
        "gsrlimit": str(max(1, min(int(limit), 10))),
        "prop": "imageinfo", "iiprop": "url|extmetadata"
    }
    response = _commons_api_get(params)
    pages = response.json().get("query", {}).get("pages", [])
    if isinstance(pages, dict):
        pages = list(pages.values())
    safe = []
    for page in pages:
        info_list = page.get("imageinfo") or []
        if not info_list:
            continue
        info = info_list[0]
        media_url = str(info.get("url", "")).strip()
        mime = str(info.get("mime", "")).lower()
        extmetadata = info.get("extmetadata") or {}
        if not media_url.startswith("https://") or not mime.startswith("video/"):
            continue
        if not media_url.lower().split("?", 1)[0].endswith((".mp4", ".webm", ".ogv", ".ogg")):
            continue
        if not _commons_license_is_reuse_safe(extmetadata):
            continue
        def meta_value(name: str) -> str:
            value = extmetadata.get(name, {})
            return str(value.get("value", "") if isinstance(value, dict) else value).strip()
        safe.append({
            "title": str(page.get("title", ""))[:240],
            "url": media_url,
            "page_url": "https://commons.wikimedia.org/wiki/" +
                        requests.utils.quote(str(page.get("title", "")).replace(" ", "_"), safe=":/"),
            "license": meta_value("LicenseShortName")[:80],
            "artist": meta_value("Artist")[:240],
            "credit": meta_value("Credit")[:240]
        })
    return safe




def _commons_search_image_files(query: str, limit: int = 8) -> List[Dict]:
    """Find reusable photographic still images with explicit CC0/public-domain metadata."""
    params = {
        "action": "query", "format": "json", "formatversion": "2",
        "generator": "search", "gsrnamespace": "6", "maxlag": "5",
        "gsrsearch": "filetype:bitmap " + query,
        "gsrlimit": str(max(1, min(int(limit), 10))),
        "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime"
    }
    response = _commons_api_get(params)
    pages = response.json().get("query", {}).get("pages", [])
    if isinstance(pages, dict):
        pages = list(pages.values())
    safe = []
    for page in pages:
        info_list = page.get("imageinfo") or []
        if not info_list:
            continue
        info = info_list[0]
        media_url = str(info.get("url", "")).strip()
        mime = str(info.get("mime", "")).lower()
        extmetadata = info.get("extmetadata") or {}
        width, height = int(info.get("width", 0) or 0), int(info.get("height", 0) or 0)
        if not media_url.startswith("https://") or mime not in {"image/jpeg", "image/png", "image/webp"}:
            continue
        if width < 900 or height < 700 or max(width, height) < 1000:
            continue
        if not _commons_license_is_reuse_safe(extmetadata):
            continue
        def meta_value(name: str) -> str:
            value = extmetadata.get(name, {})
            return str(value.get("value", "") if isinstance(value, dict) else value).strip()
        title = str(page.get("title", ""))
        safe.append({
            "title": title[:240], "url": media_url,
            "page_url": "https://commons.wikimedia.org/wiki/" +
                        requests.utils.quote(title.replace(" ", "_"), safe=":/"),
            "license": meta_value("LicenseShortName")[:80],
            "artist": meta_value("Artist")[:240], "credit": meta_value("Credit")[:240],
            "width": width, "height": height
        })
    return safe


def _gemini_visual_score_image(image_path: str, story_context: str, image_index: int) -> Dict:
    """Review a still image as an image-based scene, never as live-action footage."""
    api_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_AI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("Gemini Vision API key is not configured for image fallback.")
    with Image.open(image_path) as source:
        preview = ImageOps.exif_transpose(source).convert("RGB")
        preview.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
        buffer = __import__("io").BytesIO()
        preview.save(buffer, format="JPEG", quality=88, optimize=True)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    prompt = (
        "Review one real-animal photograph for a premium family-friendly animal story. "
        "The approved story is LOCKED and IMMUTABLE. This still image will receive subtle camera motion "
        "and graphic overlays; do not claim the photograph itself proves movement or an event. Accept "
        "only if a real animal is clearly visible and the image genuinely illustrates one specific visual "
        "beat, setting, or subject in the locked story. Reject illustrations, CGI, toys, taxidermy, logos, "
        "visible text/watermarks, collages, severe blur, tiny/obscured subjects, unsafe imagery, or unrelated "
        "animals. Do not invent actions, props, contact, rescue, emotion, identity, or cause-and-effect. "
        "Return ONLY JSON with score integer 0-100, story_match boolean, story_beat integer (0-based beat "
        "index or -1), species string, visible_action string (only what the image visibly supports), "
        "setting string, visual_quality string, reason string.\\nLOCKED STORY:\\n" + story_context[:1400]
    )
    parts = [{"text": prompt}, {"inline_data": {"mime_type": "image/jpeg", "data": encoded}}]
    errors = []
    for model_name in ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.1-flash-lite"):
        try:
            remaining = (VISUAL_SEARCH_DEADLINE - time.monotonic()) if VISUAL_SEARCH_DEADLINE else 30
            if remaining <= 4:
                raise RuntimeError("Visual search time budget exhausted before image review.")
            global _GEMINI_VISION_LAST_REQUEST_AT
            gap = 6.0 - (time.monotonic() - _GEMINI_VISION_LAST_REQUEST_AT)
            if gap > 0:
                if remaining <= gap + 4:
                    raise RuntimeError("Visual search time budget exhausted while pacing image review.")
                time.sleep(gap)
            _GEMINI_VISION_LAST_REQUEST_AT = time.monotonic()
            response = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/models/" +
                model_name + ":generateContent", params={"key": api_key},
                json={"contents": [{"parts": parts}],
                      "generationConfig": {"responseMimeType": "application/json"}},
                timeout=max(4, min(15, int(remaining)))
            )
            response.raise_for_status()
            payload = response.json()
            result = json.loads(payload["candidates"][0]["content"]["parts"][0]["text"])
            score = int(result.get("score", 0))
            if not 0 <= score <= 100:
                raise ValueError("Gemini image review returned an invalid score.")
            return {
                "score": score, "story_match": result.get("story_match") is True,
                "story_beat": int(result.get("story_beat", -1)),
                "species": str(result.get("species", ""))[:80],
                "visible_action": str(result.get("visible_action", ""))[:160],
                "setting": str(result.get("setting", ""))[:100],
                "visual_quality": str(result.get("visual_quality", ""))[:120],
                "reason": str(result.get("reason", ""))[:180]
            }
        except Exception as exc:
            errors.append(model_name + ": " + str(exc)[:150])
            response = getattr(exc, "response", None)
            status = response.status_code if response is not None else 0
            if status not in (0, 408, 429, 500, 502, 503, 504):
                break
    raise RuntimeError("All Gemini image-review models failed: " + " | ".join(errors)[:700])


def _create_motion_graphics_overlay(out_png: str, seed: str) -> None:
    """Create restrained, text-free bokeh and frame graphics for image-motion scenes."""
    width, height = VIDEO_WIDTH, VIDEO_HEIGHT
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(glow)
    rng = random.Random(int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16))
    for _ in range(22):
        x, y = rng.randint(30, width - 30), rng.randint(30, height - 30)
        radius, alpha = rng.randint(3, 13), rng.randint(8, 24)
        draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=(255, 210, 125, alpha))
    overlay.alpha_composite(glow.filter(ImageFilter.GaussianBlur(12)))
    edge = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(edge).rectangle((18, 18, width-19, height-19),
                                   outline=(255, 220, 155, 24), width=2)
    overlay.alpha_composite(edge)
    overlay.save(out_png, "PNG")


def _render_image_motion_scene(image_path: str, output_path: str, work_dir: str,
                               scene_index: int, seed: str) -> None:
    """Create a 4.2-second vertical Ken-Burns scene with restrained motion graphics."""
    overlay_path = os.path.join(work_dir, "image_motion_overlay_" + str(scene_index) + ".png")
    _create_motion_graphics_overlay(overlay_path, seed)
    zoom = (
        "zoompan=z='min(zoom+0.00065,1.10)':"
        "x='iw/2-(iw/zoom/2)+sin(on/43)*10':"
        "y='ih/2-(ih/zoom/2)+cos(on/59)*8':d=126:s=1080x1920:fps=30"
    )
    graph = (
        "[0:v]scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=2160:3840," + zoom + "[base];"
        "[1:v]format=rgba[fx];[base][fx]overlay=0:0,"
        "eq=contrast=1.045:saturation=1.07:gamma=1.02,vignette=PI/5,"
        "setsar=1,format=yuv420p[v]"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-threads", "2", "-loop", "1", "-i", image_path,
         "-loop", "1", "-i", overlay_path, "-filter_complex", graph,
         "-map", "[v]", "-an", "-t", "4.20", "-r", str(FPS),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
         "-pix_fmt", "yuv420p", output_path],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180
    )
    if not os.path.exists(output_path) or os.path.getsize(output_path) < 30 * 1024:
        raise RuntimeError("Image-motion scene failed output validation.")


def download_commons_story_images(
    queries: List[str], work_dir: str, candidate_start: int, max_scenes: int,
    story_context: str, target_species: List[str], missing_species: List[str],
    historical_fingerprints: List[Dict], run_fingerprints: List[Dict]
) -> List[str]:
    """Build a distinct image-motion fallback from verified CC0/public-domain photographs."""
    results: List[str] = []
    seen_titles = set()
    missing_targets = set(missing_species)
    covered_missing = set()
    prioritized_queries = []
    for species in missing_species:
        prioritized_queries.extend([
            species + " animal photograph",
            species + " wildlife portrait",
            species + " natural behavior"
        ])
    prioritized_queries.extend(queries)
    image_queries = list(dict.fromkeys(q for q in prioritized_queries if q.strip()))[:24]
    for query in image_queries:
        if time.monotonic() >= VISUAL_SEARCH_DEADLINE or len(results) >= max_scenes:
            break
        try:
            files = _commons_search_image_files(query, limit=8)
        except Exception as exc:
            print("Wikimedia still-image query skipped: " + query + " | " + str(exc)[:160])
            response = getattr(exc, "response", None)
            if response is not None and response.status_code == 429:
                print("Stopping still-image search after repeated Commons HTTP 429 responses.")
                break
            continue
        for item in files:
            if time.monotonic() >= VISUAL_SEARCH_DEADLINE or len(results) >= max_scenes:
                break
            title = item["title"]
            if not title or title in seen_titles:
                continue
            seen_titles.add(title)
            index = candidate_start + len(results)
            raw_path = os.path.join(work_dir, "commons_image_raw_" + str(index))
            normalized_path = os.path.join(work_dir, "commons_image_" + str(index) + ".jpg")
            motion_path = os.path.join(work_dir, "image_motion_scene_" + str(index) + ".mp4")
            try:
                with requests.get(item["url"], timeout=(8, 25), stream=True,
                                  headers={"User-Agent": "FuroraHavenBot/1.1 (automated media sourcing)"}) as media:
                    media.raise_for_status()
                    total = 0
                    with open(raw_path, "wb") as handle:
                        for chunk in media.iter_content(chunk_size=512 * 1024):
                            if not chunk:
                                continue
                            total += len(chunk)
                            if total > 20 * 1024 * 1024:
                                raise RuntimeError("Commons still image exceeds 20 MB safety ceiling")
                            handle.write(chunk)
                if total < 20 * 1024:
                    raise RuntimeError("Commons still image is too small")
                with Image.open(raw_path) as source:
                    image = ImageOps.exif_transpose(source).convert("RGB")
                    if image.width < 900 or image.height < 700:
                        raise RuntimeError("Commons still image dimensions are below quality minimum")
                    image.thumbnail((2200, 2200), Image.Resampling.LANCZOS)
                    image.save(normalized_path, "JPEG", quality=92, optimize=True)
                verdict = _gemini_visual_score_image(normalized_path, story_context, index)
                species = _canonical_species(verdict.get("species", ""))
                if (verdict["score"] < MIN_VISUAL_MATCH_SCORE or not verdict["story_match"] or
                        verdict["story_beat"] < 0 or species not in target_species or
                        not verdict["visible_action"]):
                    raise RuntimeError("Gemini image gate rejected mismatch/weak evidence: " + verdict.get("reason", ""))
                if missing_targets - covered_missing and species not in (missing_targets - covered_missing):
                    raise RuntimeError("Image-motion fallback is prioritizing a species missing from live-action coverage.")
                _render_image_motion_scene(
                    normalized_path, motion_path, work_dir, index, title + "|" + story_context[:160]
                )
                fingerprint = fingerprint_video_clip(motion_path)
                if is_duplicate_fingerprint(fingerprint, historical_fingerprints + run_fingerprints):
                    raise RuntimeError("near-duplicate image-motion scene already exists in Furora visual archive")
                run_fingerprints.extend(
                    {"sha256": fingerprint["sha256"], "dhash": frame["dhash"]}
                    for frame in fingerprint["frames"]
                )
                with open(normalized_path, "rb") as image_handle:
                    image_sha256 = hashlib.sha256(image_handle.read()).hexdigest()
                VERIFIED_CLIP_METADATA[os.path.abspath(motion_path)] = {
                    **verdict, "species": species, "visual_type": "image_motion",
                    "image_sha256": image_sha256, "source_image": title
                }
                FOOTAGE_SOURCE_METADATA[os.path.abspath(motion_path)] = {
                    "source": "Wikimedia Commons still image + FFmpeg motion graphics",
                    "page_url": item["page_url"], "title": title, "license": item["license"],
                    "artist": item["artist"], "credit": item["credit"]
                }
                results.append(motion_path)
                if species in missing_targets:
                    covered_missing.add(species)
                print("Image-motion fallback accepted: " + species + " | " +
                      item["license"] + " | story beat " + str(verdict["story_beat"]))
            except Exception as exc:
                print("Commons image-motion candidate skipped: " + title + " | " + str(exc)[:200])
                for path in (motion_path, normalized_path):
                    try:
                        if os.path.exists(path):
                            os.remove(path)
                    except OSError:
                        pass
            finally:
                try:
                    if os.path.exists(raw_path):
                        os.remove(raw_path)
                except OSError:
                    pass
                gc.collect()
    return results


def download_commons_story_candidates(
    queries: List[str], work_dir: str, candidate_start: int,
    max_candidates: int, historical_fingerprints: List[Dict],
    run_fingerprints: List[Dict]
) -> List[str]:
    """Bounded Commons fallback. Every candidate still passes fingerprint and Gemini gates."""
    results: List[str] = []
    seen_titles = set()
    for query in queries[:18]:
        if time.monotonic() >= VISUAL_SEARCH_DEADLINE or len(results) >= max_candidates:
            break
        try:
            files = _commons_search_video_files(query, limit=8)
        except Exception as exc:
            print("Wikimedia Commons query skipped: " + query + " | " + str(exc)[:160])
            response = getattr(exc, "response", None)
            if response is not None and response.status_code == 429:
                print("Stopping Commons search after repeated HTTP 429 responses; avoiding further API pressure.")
                break
            continue
        for item in files:
            if time.monotonic() >= VISUAL_SEARCH_DEADLINE or len(results) >= max_candidates:
                break
            title = item["title"]
            if not title or title in seen_titles:
                continue
            seen_titles.add(title)
            index = candidate_start + len(results)
            raw = os.path.join(work_dir, "commons_raw_" + str(index))
            prefix = os.path.join(work_dir, "commons_clip_" + str(index))
            generated = []
            try:
                with requests.get(item["url"], timeout=(8, 30), stream=True,
                                  headers={"User-Agent": "FuroraHavenBot/1.0 (automated media sourcing)"}) as media:
                    media.raise_for_status()
                    total = 0
                    content_length = int(media.headers.get("Content-Length") or 0)
                    if content_length > 250 * 1024 * 1024:
                        raise RuntimeError("Commons source exceeds 250 MB safety ceiling")
                    with open(raw, "wb") as handle:
                        for chunk in media.iter_content(chunk_size=1024 * 1024):
                            if not chunk:
                                continue
                            total += len(chunk)
                            if total > 250 * 1024 * 1024:
                                raise RuntimeError("Commons source exceeds 250 MB safety ceiling")
                            handle.write(chunk)
                if total < 32 * 1024:
                    raise RuntimeError("Commons source is too small")
                generated = _extract_vertical_segments(raw, prefix, max_segments=3)
                for part_index, path in enumerate(generated):
                    if len(results) >= max_candidates:
                        break
                    fingerprint = fingerprint_video_clip(path)
                    if is_duplicate_fingerprint(fingerprint, historical_fingerprints + run_fingerprints):
                        raise RuntimeError("near-duplicate Commons footage already exists in Furora visual archive")
                    run_fingerprints.extend(
                        {"sha256": fingerprint["sha256"], "dhash": frame["dhash"]}
                        for frame in fingerprint["frames"]
                    )
                    FOOTAGE_SOURCE_METADATA[os.path.abspath(path)] = {
                        "source": "Wikimedia Commons", "page_url": item["page_url"],
                        "title": title, "license": item["license"],
                        "artist": item["artist"], "credit": item["credit"]
                    }
                    results.append(path)
                    print("Wikimedia Commons candidate accepted for review: " + title +
                          " | " + item["license"] + " | segment " + str(part_index + 1))
            except Exception as exc:
                print("Wikimedia Commons candidate skipped: " + title + " | " + str(exc)[:180])
                for path in generated:
                    try:
                        if path in results:
                            results.remove(path)
                        FOOTAGE_SOURCE_METADATA.pop(os.path.abspath(path), None)
                        if os.path.exists(path):
                            os.remove(path)
                    except OSError:
                        pass
            finally:
                try:
                    if os.path.exists(raw):
                        os.remove(raw)
                except OSError:
                    pass
                gc.collect()
    return results



def download_safe_animal_clips(keywords: str, work_dir: str, needed: int = 10, script_context: str = "") -> List[str]:
    """Search bounded, story-specific queries and fail closed on species mismatch."""
    global TARGET_STORY_SPECIES, REQUIRED_STORY_SPECIES, VISUAL_SEARCH_DEADLINE, PIXABAY_DISCOVERY_DEADLINE
    # Split the bounded 12-minute visual budget: Pixabay discovery gets at most 4 minutes,
    # leaving a real window for Commons fallback, candidate review, and final verification.
    needed = max(int(needed or 0), MIN_VERIFIED_VISUAL_SCENES)
    search_started = time.monotonic()
    VISUAL_SEARCH_DEADLINE = search_started + (12 * 60)
    PIXABAY_DISCOVERY_DEADLINE = search_started + (4 * 60)
    print("Visual search budget: Pixabay discovery <= 4 min; Commons fallback/review reserved within 12 min.")
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        print("PIXABAY_API_KEY missing; skipping Pixabay and trying the CC0/public-domain Commons fallback.")
    targets = extract_story_animal_keywords(script_context, keywords)
    if not targets:
        raise RuntimeError("Visual Quality Gate: queued story must name at least one concrete animal species.")
    TARGET_STORY_SPECIES = list(dict.fromkeys(_canonical_species(x) for x in targets))[:3]
    REQUIRED_STORY_SPECIES = TARGET_STORY_SPECIES[:1] if DRAFT_VISUAL_MODE else list(TARGET_STORY_SPECIES)
    if DRAFT_VISUAL_MODE and len(TARGET_STORY_SPECIES) > 1:
        print("TEMPORARY DRAFT VISUAL MODE: primary species is mandatory; secondary species coverage is best-effort.")
    if not TARGET_STORY_SPECIES:
        raise RuntimeError("Visual Quality Gate: no supported target species identified.")
    # Build a diversified, species-specific search pool. Avoid "close up" as a
    # default because it often returns unusable macro footage with no story context.
    # Alias searches improve recall, while the independent Vision + species gates
    # below remain strict and are never bypassed.
    species_aliases = {
        "dog": ["dog", "puppy", "golden retriever", "labrador"],
        "cat": ["cat", "kitten"], "rabbit": ["rabbit", "bunny"],
        "horse": ["horse", "pony"], "deer": ["deer", "fawn"],
        "duck": ["duck", "duckling"], "bird": ["bird", "songbird"],
        "elephant": ["elephant"], "fox": ["fox"], "otter": ["otter"],
        "panda": ["panda"], "red panda": ["red panda"], "squirrel": ["squirrel"],
        "owl": ["owl"], "raccoon": ["raccoon"], "turtle": ["turtle"],
        "monkey": ["monkey"], "dolphin": ["dolphin"], "seal": ["seal"],
        "capybara": ["capybara"], "lion": ["lion"], "tiger": ["tiger"],
        "bear": ["bear"], "wolf": ["wolf"], "zebra": ["zebra"],
        "giraffe": ["giraffe"], "kangaroo": ["kangaroo"], "koala": ["koala"],
        "penguin": ["penguin"], "parrot": ["parrot"], "eagle": ["eagle"],
        "owl": ["owl"], "frog": ["frog"], "snake": ["snake"],
        "octopus": ["octopus"], "whale": ["whale"], "shark": ["shark"],
        "hedgehog": ["hedgehog"], "hamster": ["hamster"], "beaver": ["beaver"],
        "sloth": ["sloth"], "meerkat": ["meerkat"], "flamingo": ["flamingo"],
        "peacock": ["peacock"], "swan": ["swan"], "goose": ["goose"],
        "chimpanzee": ["chimpanzee"], "gorilla": ["gorilla"], "leopard": ["leopard"],
        "cheetah": ["cheetah"], "moose": ["moose"], "walrus": ["walrus"],
        "crab": ["crab"], "butterfly": ["butterfly"], "bee": ["bee"]
    }
    # Stock libraries index simple species/action tags much better than story prose.
    # Search broad, common behavior first; keep exact hook/beat searches as a later
    # precision pass so rare props and locations cannot consume the entire candidate budget.
    action_terms = [
        "playing", "running", "walking", "jumping", "chasing", "swimming",
        "splashing", "grooming", "stretching", "looking", "eating",
        "resting", "playing outdoors", "running grass", "playing together",
        "natural behavior", "wildlife", "playing park"
    ]
    queries = []
    # Preserve exact pair-interaction searches for multi-species stories; those
    # beats cannot be represented honestly by unrelated single-species clips.
    if len(TARGET_STORY_SPECIES) >= 2:
        queries.extend(extract_story_beat_queries(script_context, keywords))
    per_species = []
    for target in TARGET_STORY_SPECIES:
        aliases = species_aliases.get(target, [target])
        species_queries = []
        for action in action_terms:
            species_queries.append(f"{target} {action}")
        for alias in aliases:
            if alias != target:
                species_queries.extend(f"{alias} {action}" for action in
                    ("playing", "running", "walking", "jumping", "outdoors"))
        species_queries.extend([target, target + " animal", target + " nature"])
        per_species.append(list(dict.fromkeys(species_queries)))

    # Interleave species searches so a multi-species story receives a fair search budget.
    for index in range(max((len(items) for items in per_species), default=0)):
        for items in per_species:
            if index < len(items):
                queries.append(items[index])

    # Precision searches are a second pass, not the first candidates reviewed.
    queries.extend(extract_hook_visual_queries(script_context, keywords))
    if len(TARGET_STORY_SPECIES) == 1:
        queries.extend(extract_story_beat_queries(script_context, keywords))
    if len(TARGET_STORY_SPECIES) >= 2:
        pair = TARGET_STORY_SPECIES[:2]
        pair_text = " ".join(pair)
        queries.extend([
            pair_text + " together", pair_text + " playing together",
            pair_text + " gentle interaction", pair_text + " friendship"
        ])
        if set(pair) == {"dog", "cat"}:
            queries.extend([
                "dog kitten friendship", "dog cat together",
                "puppy kitten playing", "dog kitten cuddling"
            ])
    raw_kws = [simplify_query_keyword(k) for k in keywords.split(",") if k.strip()]
    for q in raw_kws:
        if any(_canonical_species(target) in q.lower() for target in TARGET_STORY_SPECIES):
            queries.append(q)
    queries = list(dict.fromkeys(q[:90] for q in queries if q.strip()))[:60]
    accepted, seen_ids = [], set()
    candidate_count, max_candidates, batch_size = 0, 18, 6
    excluded_terms = tuple(STRICT_BANNED_WORDS) + tuple(VISUAL_EXCLUDE_TERMS)
    durations = ["5.5", "5.8", "5.6", "5.7", "5.5", "5.8"]
    fingerprint_sheet = ensure_visual_fingerprint_sheet(get_google_sheet().spreadsheet)
    historical_fingerprints = load_visual_fingerprints(fingerprint_sheet)
    run_fingerprints = []
    for round_no in range(10):
        if not api_key:
            break
        if time.monotonic() >= PIXABAY_DISCOVERY_DEADLINE:
            print("Pixabay discovery budget reached; preserving remaining time for Commons fallback.")
            break
        batch, round_queries = [], queries[round_no * 6:(round_no + 1) * 6]
        print("Pixabay story-specific round " + str(round_no + 1) + ": " + str(len(round_queries)) + " queries; targets=" + ", ".join(TARGET_STORY_SPECIES))
        for query in round_queries:
            if time.monotonic() >= PIXABAY_DISCOVERY_DEADLINE:
                print("Pixabay discovery budget reached while querying; reserving Commons time.")
                break
            if len(batch) >= batch_size or candidate_count + len(batch) >= max_candidates:
                break
            try:
                url = ("https://pixabay.com/api/videos/?key=" + api_key +
                       "&q=" + requests.utils.quote(query) +
                       "&category=animals&order=popular&per_page=50&safesearch=true")
                response = requests.get(url, timeout=10)
                response.raise_for_status()
                hits = response.json().get("hits", [])
                hits.sort(key=lambda hit: max((v.get("width", 0) * v.get("height", 0)
                    for v in hit.get("videos", {}).values() if isinstance(v, dict)), default=0), reverse=True)
                for hit in hits:
                    if time.monotonic() >= PIXABAY_DISCOVERY_DEADLINE:
                        print("Pixabay discovery budget reached while processing results; reserving Commons time.")
                        break
                    if len(batch) >= batch_size or candidate_count + len(batch) >= max_candidates: break
                    vid = hit.get("id")
                    if vid is None or str(vid) in seen_ids: continue
                    tags = str(hit.get("tags", "")).lower()
                    if any(re.search(r"\b" + re.escape(x) + r"\b", tags) for x in excluded_terms): continue
                    variants = hit.get("videos", {})
                    info = next((variants.get(sz) for sz in ("large", "medium", "small")
                                 if variants.get(sz) and variants[sz].get("url")), None)
                    if not info: continue
                    candidate_index = candidate_count + len(batch)
                    raw = os.path.join(work_dir, "raw_clip_" + str(candidate_index) + ".mp4")
                    output_prefix = os.path.join(work_dir, "clip_" + str(candidate_index))
                    generated = []
                    try:
                        # Stream to disk; never load the source into memory.
                        # 250 MB is a bounded ceiling, replacing the old 80 MB stop.
                        with requests.get(info["url"], timeout=(8, 30), stream=True) as media:
                            media.raise_for_status()
                            total_bytes = 0
                            content_length = int(media.headers.get("Content-Length") or 0)
                            if content_length > 250 * 1024 * 1024:
                                raise RuntimeError("source clip exceeds 250 MB safety ceiling")
                            with open(raw, "wb") as handle:
                                for chunk in media.iter_content(chunk_size=1024 * 1024):
                                    if not chunk:
                                        continue
                                    total_bytes += len(chunk)
                                    if total_bytes > 250 * 1024 * 1024:
                                        raise RuntimeError("source clip exceeds 250 MB safety ceiling")
                                    handle.write(chunk)
                        if total_bytes < 32 * 1024:
                            raise RuntimeError("source clip is too small")
                        generated = _extract_vertical_segments(raw, output_prefix, max_segments=3)
                        for part_index, out in enumerate(generated):
                            if len(batch) >= batch_size or candidate_count + len(batch) >= max_candidates:
                                break
                            print("Fingerprinting source " + str(vid) + " segment " + str(part_index + 1) + " before visual review.")
                            fingerprint = fingerprint_video_clip(out)
                            if is_duplicate_fingerprint(fingerprint, historical_fingerprints + run_fingerprints):
                                raise RuntimeError("near-duplicate scene already exists in Furora visual archive")
                            run_fingerprints.extend(
                                {"sha256": fingerprint["sha256"], "dhash": frame["dhash"]}
                                for frame in fingerprint["frames"]
                            )
                            batch.append(out)
                        if generated and any(path in batch for path in generated):
                            seen_ids.add(str(vid))
                    except Exception as exc:
                        print("Pixabay candidate skipped: " + str(vid) + " | " + str(exc)[:140])
                        for p in generated:
                            try:
                                if os.path.exists(p):
                                    if p in batch:
                                        batch.remove(p)
                                    os.remove(p)
                            except OSError:
                                pass
                    finally:
                        if os.path.exists(raw):
                            try:
                                os.remove(raw)
                            except OSError:
                                pass
                        gc.collect()
            except Exception as exc:
                print("Pixabay query skipped: " + query + " | " + str(exc)[:150])
        candidate_count += len(batch)
        if batch:
            print("Submitting " + str(len(batch)) + " candidate clips to strict Gemini Vision review.")
            reviewed = rank_story_clips_by_visual_match(
                batch, script_context[:900], work_dir, minimum_score=MIN_VISUAL_MATCH_SCORE
            )
            for path in reviewed:
                species = _canonical_species(VERIFIED_CLIP_METADATA.get(os.path.abspath(path), {}).get("species", ""))
                if species in TARGET_STORY_SPECIES:
                    accepted.append(path)
                else:
                    print("Rejecting species mismatch: " + species)
                    try: os.remove(path)
                    except OSError: pass
        counts = {s: sum(1 for p in accepted if _canonical_species(VERIFIED_CLIP_METADATA.get(os.path.abspath(p), {}).get("species", "")) == s) for s in TARGET_STORY_SPECIES}
        print("Verified target footage counts: " + str(counts))
        if all(counts.get(s, 0) >= 1 for s in REQUIRED_STORY_SPECIES) and len(accepted) >= MIN_VERIFIED_VISUAL_SCENES: break
    counts = {s: sum(1 for p in accepted if _canonical_species(VERIFIED_CLIP_METADATA.get(os.path.abspath(p), {}).get("species", "")) == s) for s in TARGET_STORY_SPECIES}
    missing_species = [s for s in REQUIRED_STORY_SPECIES if counts.get(s, 0) < 1]
    # Commons is also needed when Pixabay found the required species but not
    # enough distinct usable shots for the live-action edit gate.
    footage_shortfall = len(accepted) < MIN_VERIFIED_VISUAL_SCENES
    if (missing_species or footage_shortfall) and time.monotonic() < VISUAL_SEARCH_DEADLINE:
        fallback_reason = (
            "missing species: " + ", ".join(missing_species)
            if missing_species else
            "only " + str(len(accepted)) + " verified shots; " + str(needed) + " required"
        )
        print("Pixabay coverage incomplete (" + fallback_reason + "); starting reserved Wikimedia Commons CC0/public-domain fallback. Remaining visual seconds=" + str(max(0, int(VISUAL_SEARCH_DEADLINE - time.monotonic()))))
        commons_candidates = download_commons_story_candidates(
            queries, work_dir, candidate_count, 18, historical_fingerprints, run_fingerprints
        )
        if commons_candidates:
            reviewed = rank_story_clips_by_visual_match(
                commons_candidates, script_context[:900], work_dir, minimum_score=MIN_VISUAL_MATCH_SCORE
            )
            for path in reviewed:
                species = _canonical_species(VERIFIED_CLIP_METADATA.get(os.path.abspath(path), {}).get("species", ""))
                if species in TARGET_STORY_SPECIES:
                    accepted.append(path)
                else:
                    print("Rejecting Commons species mismatch: " + species)
                    try:
                        os.remove(path)
                    except OSError:
                        pass
        counts = {s: sum(1 for p in accepted if _canonical_species(VERIFIED_CLIP_METADATA.get(os.path.abspath(p), {}).get("species", "")) == s) for s in TARGET_STORY_SPECIES}
        print("Verified footage counts after Commons fallback: " + str(counts))
    missing_species = [s for s in REQUIRED_STORY_SPECIES if counts.get(s, 0) < 1]
    # Live-action remains the preferred tier.
    # If fewer than the temporary draft-mode scene target survive, use a separately
    # reviewed CC0/PD photograph tier with real camera
    # motion and graphic overlays; never call these scenes live-action footage.
    if missing_species or len(accepted) < MIN_VERIFIED_VISUAL_SCENES:
        image_deadline = search_started + (16 * 60)
        if time.monotonic() < image_deadline:
            VISUAL_SEARCH_DEADLINE = image_deadline
            print(
                "Live-action coverage is short (clips=" + str(len(accepted)) +
                ", missing_species=" + str(missing_species) +
                "); starting CC0/public-domain image-motion fallback."
            )
            image_scenes = download_commons_story_images(
                queries, work_dir, candidate_count + 100,
                max(MIN_VERIFIED_VISUAL_SCENES - len(accepted), len(missing_species), 0),
                script_context[:1400], TARGET_STORY_SPECIES, missing_species,
                historical_fingerprints, run_fingerprints
            )
            accepted.extend(image_scenes)
            counts = {
                species: sum(
                    1 for path in accepted
                    if _canonical_species(VERIFIED_CLIP_METADATA.get(os.path.abspath(path), {}).get("species", "")) == species
                )
                for species in TARGET_STORY_SPECIES
            }
            missing_species = [species for species in REQUIRED_STORY_SPECIES if counts.get(species, 0) < 1]
            print("Verified video/image-motion scene counts: " + str(counts))
    missing_required_species = [
        species for species in REQUIRED_STORY_SPECIES
        if not any(
            _canonical_species(VERIFIED_CLIP_METADATA.get(os.path.abspath(path), {}).get("species", "")) == species
            for path in accepted
        )
    ]
    if missing_required_species:
        raise RuntimeError(
            "Visual Quality Gate: no verified video or image-motion scene for primary story species: " +
            ", ".join(missing_required_species) + "."
        )
    if len(accepted) < MIN_VERIFIED_VISUAL_SCENES:
        raise RuntimeError(
            "Visual Quality Gate: fewer than " + str(MIN_VERIFIED_VISUAL_SCENES) +
            " unique verified video/image-motion scenes are available; " +
            str(len(accepted)) + " passed. No slideshow or repeated-frame padding will be published."
        )
    print(
        "Adaptive visual mode: " +
        str(sum(1 for path in accepted if VERIFIED_CLIP_METADATA.get(os.path.abspath(path), {}).get("visual_type") == "image_motion")) +
        " image-motion scenes, " +
        str(sum(1 for path in accepted if VERIFIED_CLIP_METADATA.get(os.path.abspath(path), {}).get("visual_type") != "image_motion")) +
        " live-action scenes; species=" + str(counts) + "."
    )
    return accepted[:18]


def create_subtitle_png(text: str, is_hook: bool, out_png: str):
    w, h = 980, 240
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    fnt = find_font(60 if is_hook else 50)

    words = text.split()
    lines = []
    cur = []
    for wd in words:
        test = " ".join(cur + [wd])
        bbox = draw.textbbox((0, 0), test, font=fnt)
        if cur and (bbox[2] - bbox[0]) > 840:
            lines.append(" ".join(cur))
            cur = [wd]
        else:
            cur.append(wd)
    if cur:
        lines.append(" ".join(cur))
    lines = lines[:2]

    line_h = 70
    total_h = len(lines) * line_h
    y0 = (h - total_h) // 2

    for i, ln in enumerate(lines):
        bbox = draw.textbbox((0, 0), ln, font=fnt)
        lw = bbox[2] - bbox[0]
        lx = (w - lw) // 2
        ly = y0 + i * line_h
        fill = (250, 204, 21, 255) if is_hook else (255, 255, 255, 255)
        draw.text((lx, ly), ln, font=fnt, fill=fill, stroke_width=4, stroke_fill=(0, 0, 0, 245))

    img.save(out_png, "PNG")


def build_subtitle_track(segs: List[Dict], voice_dur: float, work_dir: str) -> str:
    sub_dir = os.path.join(work_dir, "subs")
    os.makedirs(sub_dir, exist_ok=True)
    blank = os.path.join(sub_dir, "blank.png")
    Image.new("RGBA", (980, 240), (0, 0, 0, 0)).save(blank, "PNG")

    entries = []
    cursor = 0.0
    for idx, s in enumerate(segs):
        st, en = s["start"], min(s["end"], voice_dur)
        if st >= voice_dur or en <= st:
            continue
        if st > cursor + 0.02:
            entries.append((blank, st - cursor))
        sp = os.path.join(sub_dir, f"s_{idx}.png")
        create_subtitle_png(s["text"], s["is_hook"], sp)
        entries.append((sp, en - st))
        cursor = en
    if cursor < voice_dur:
        entries.append((blank, voice_dur - cursor))
    if not entries:
        entries.append((blank, voice_dur))

    list_txt = os.path.join(sub_dir, "list.txt")
    with open(list_txt, "w", encoding="utf-8") as f:
        for p, d in entries:
            f.write(f"file '{escape_ff_path(p)}'\nduration {d:.3f}\n")
        f.write(f"file '{escape_ff_path(entries[-1][0])}'\n")

    out_mov = os.path.join(work_dir, "subs.mov")
    subprocess.run(
        [
            "ffmpeg", "-y", "-threads", "2", "-f", "concat", "-safe", "0", "-i", list_txt,
            "-vf", f"fps={FPS},format=yuva420p", "-c:v", "png", out_mov
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    return out_mov


def build_branded_outro_overlay(full_logo: Image.Image, out_png: str):
    """
    Make a compact transparent logo plate that sits over the final moving shot.
    It does not append a static end card or add extra runtime to the Short.
    """
    canvas = Image.new("RGBA", (VIDEO_WIDTH, VIDEO_HEIGHT), (0, 0, 0, 0))
    max_w, max_h = 500, 500
    ratio = min(max_w / full_logo.width, max_h / full_logo.height)
    logo = full_logo.resize(
        (max(1, int(full_logo.width * ratio)), max(1, int(full_logo.height * ratio))),
        Image.Resampling.LANCZOS
    )

    plate_w = min(570, logo.width + 64)
    plate_h = min(570, logo.height + 54)
    x = (VIDEO_WIDTH - plate_w) // 2
    y = VIDEO_HEIGHT - plate_h - 170

    plate = Image.new("RGBA", (plate_w, plate_h), (0, 0, 0, 0))
    pd = ImageDraw.Draw(plate)
    pd.rounded_rectangle(
        (0, 0, plate_w - 1, plate_h - 1),
        radius=42,
        fill=(8, 22, 43, 172),
        outline=(245, 185, 55, 105),
        width=2
    )
    lx = (plate_w - logo.width) // 2
    ly = (plate_h - logo.height) // 2
    plate.alpha_composite(logo, (lx, ly))
    canvas.alpha_composite(plate, (x, y))
    canvas.save(out_png, "PNG")


def create_thumbnail(title: str, first_clip: str, out_jpg: str, work_dir: str):
    frame_p = os.path.join(work_dir, "thumb_raw.png")
    subprocess.run(
        ["ffmpeg", "-y", "-threads", "2", "-i", first_clip, "-ss", "00:00:00.5", "-vframes", "1", frame_p],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    bg = Image.open(frame_p).resize((VIDEO_WIDTH, VIDEO_HEIGHT), Image.Resampling.LANCZOS).convert("RGBA")
    os.remove(frame_p)

    ov = Image.new("RGBA", (VIDEO_WIDTH, VIDEO_HEIGHT), (0, 0, 0, 95))
    canvas = Image.alpha_composite(bg, ov)
    draw = ImageDraw.Draw(canvas)
    fnt = find_font(64)
    clean_t = re.sub(r"#\w+", "", title).strip()[:65]

    words = clean_t.split()
    lines = []
    cur = []
    for wd in words:
        test = " ".join(cur + [wd])
        bbox = draw.textbbox((0, 0), test, font=fnt)
        if cur and (bbox[2] - bbox[0]) > 880:
            lines.append(" ".join(cur))
            cur = [wd]
        else:
            cur.append(wd)
    if cur:
        lines.append(" ".join(cur))
    lines = lines[:3]

    line_h = 84
    total_h = len(lines) * line_h
    y0 = (VIDEO_HEIGHT - total_h) // 2
    for i, ln in enumerate(lines):
        bbox = draw.textbbox((0, 0), ln, font=fnt)
        lw = bbox[2] - bbox[0]
        lx = (VIDEO_WIDTH - lw) // 2
        ly = y0 + i * line_h
        draw.text((lx, ly), ln, font=fnt, fill=(250, 204, 21, 255), stroke_width=5, stroke_fill=(0, 0, 0, 255))

    canvas.convert("RGB").save(out_jpg, "JPEG", quality=92)


def _animal_family(species_name: str) -> str:
    value = (species_name or "").lower()
    if any(x in value for x in ("dog", "puppy", "canine", "retriever", "labrador")): return "dog"
    if any(x in value for x in ("cat", "kitten", "feline")): return "cat"
    if any(x in value for x in ("bird", "eagle", "owl", "duck", "goose", "seagull", "parrot", "pigeon", "sparrow", "tit")): return "bird"
    if any(x in value for x in ("rabbit", "bunny", "hare")): return "rabbit"
    if any(x in value for x in ("horse", "pony", "equine")): return "horse"
    if any(x in value for x in ("deer", "fawn")): return "deer"
    if any(x in value for x in ("fox",)): return "fox"
    if any(x in value for x in ("bear", "panda")): return "bear"
    if any(x in value for x in ("squirrel",)): return "squirrel"
    return re.sub(r"[^a-z]+", " ", value).strip().split(" ")[0] if value else ""

def _canonical_species(species_name: str) -> str:
    value = re.sub(r"[^a-z ]+", " ", (species_name or "").lower()).strip()
    aliases = [
        (("golden retriever", "labrador", "puppy", "canine", "dog"), "dog"),
        (("kitten", "feline", "cat"), "cat"), (("red panda",), "red panda"),
        (("panda",), "panda"), (("crow",), "crow"), (("seagull",), "seagull"),
        (("eagle",), "eagle"), (("owl",), "owl"), (("parrot",), "parrot"),
        (("duck",), "duck"), (("rabbit", "bunny", "hare"), "rabbit"),
        (("horse", "pony"), "horse"), (("deer", "fawn"), "deer"),
        (("elephant",), "elephant"), (("lion",), "lion"), (("tiger",), "tiger"),
        (("monkey",), "monkey"), (("octopus",), "octopus"), (("dolphin",), "dolphin"),
        (("whale",), "whale"), (("turtle", "tortoise"), "turtle"),
        (("fish", "koi"), "fish"), (("seal",), "seal"), (("crab",), "crab"),
        (("otter",), "otter"), (("fox",), "fox"), (("squirrel",), "squirrel"),
        (("bird",), "bird")
    ]
    for names, canonical in aliases:
        if any(name in value for name in names):
            return canonical
    return value.split()[0] if value else ""


def order_clips_for_retention(clips: List[str], scene_prompts: str = "") -> List[str]:
    """Arrange verified clips by locked story beats, then use action strength within each beat."""
    def meta(path): return VERIFIED_CLIP_METADATA.get(os.path.abspath(path), {})
    weights = {"jump":5,"leap":5,"run":5,"chase":5,"splash":5,"swim":4,"play":4,"catch":5,"pounce":5,"fetch":4,"climb":4,"fly":4,"flap":3,"roll":3,"spin":3,"paw":3,"nudge":3,"walk":1}
    def action_score(path):
        action = meta(path).get("visible_action", "").lower()
        activity = sum(v for k,v in weights.items() if re.search(r"\b" + re.escape(k) + r"s?\b", action))
        return activity + int(meta(path).get("score", 0)) / 100.0
    try:
        parsed = json.loads(scene_prompts) if scene_prompts else []
        if isinstance(parsed, dict): parsed = parsed.get("scenes", parsed.get("action_prompts", []))
        beats = [str(x) for x in parsed if str(x).strip()] if isinstance(parsed, list) else []
    except Exception:
        beats = [scene_prompts] if scene_prompts else []
    def tokens(value):
        stop = {"the","and","with","from","that","this","then","into","while","same","animal","camera","scene","shot","close","wide"}
        return {x for x in re.findall(r"[a-z]{3,}", str(value).lower()) if x not in stop}
    beat_tokens = [tokens(x) for x in beats]
    def beat_index(path):
        verified_beat = meta(path).get("story_beat", -1)
        try:
            verified_beat = int(verified_beat)
        except (TypeError, ValueError):
            verified_beat = -1
        if verified_beat >= 0:
            return verified_beat
        action = tokens(meta(path).get("visible_action", ""))
        if not beat_tokens or not action: return len(beat_tokens)
        scores = [len(action & target) / max(1, len(action | target)) for target in beat_tokens]
        best = max(range(len(scores)), key=lambda i: scores[i])
        return best if scores[best] >= 0.08 else len(beat_tokens)
    targets = list(TARGET_STORY_SPECIES)
    groups = {}
    for path in clips:
        species = _canonical_species(meta(path).get("species", ""))
        if species in targets: groups.setdefault(species, []).append(path)
    required_targets = targets[:1] if DRAFT_VISUAL_MODE else targets
    if not groups or any(not groups.get(s) for s in required_targets):
        raise RuntimeError("Visual Quality Gate: no verified clip for the primary required story species.")
    # In temporary draft mode, secondary species are best-effort: include them
    # whenever independently verified footage exists, but do not block rendering.
    available_targets = [s for s in targets if groups.get(s)]
    ranked = {s: sorted(groups[s], key=lambda p: (beat_index(p), -action_score(p))) for s in available_targets}
    # do not alternate species mechanically; preserve verified story-beat order in the final edit.
    chosen = [ranked[s][0] for s in available_targets]
    chosen_ids = {os.path.abspath(p) for p in chosen}
    remaining = sorted(
        (p for p in clips if os.path.abspath(p) not in chosen_ids),
        key=lambda p: (beat_index(p), -action_score(p))
    )
    for path in remaining:
        if len(chosen) >= 8:
            break
        chosen.append(path)
    chosen.sort(key=lambda p: (beat_index(p), -action_score(p)))
    if not chosen:
        raise RuntimeError("Visual Quality Gate: no verified story-matching clip is available.")
    print("Selected story species: " + ", ".join(targets))
    print("Story-beat edit order: " + " | ".join(meta(p).get("species", "animal") + ": " + meta(p).get("visible_action", "moment") for p in chosen))
    return chosen
def usable_footage_capacity(clips: List[str]) -> float:
    """Return verified source duration available after per-clip safety margins and xfade overlaps."""
    if len(clips) < MIN_VERIFIED_VISUAL_SCENES:
        raise RuntimeError("Visual Edit Quality Gate: at least " + str(MIN_VERIFIED_VISUAL_SCENES) + " unique verified visual scenes are required.")
    transition = SHOT_TRANSITION_SECONDS
    source_total = 0.0
    for clip in clips:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", clip],
            capture_output=True, text=True, check=True
        )
        try:
            source_duration = float(probe.stdout.strip())
        except (TypeError, ValueError):
            raise RuntimeError("Visual Edit Quality Gate: could not read source duration: " + clip)
        usable = source_duration - 0.05
        if usable < 0.80:
            raise RuntimeError("Visual Edit Quality Gate: verified source clip is shorter than 0.85 seconds; fetch another usable shot: " + clip)
        source_total += usable
    return max(0.0, source_total - transition * (len(clips) - 1))


def build_story_motion_filter(shot_index: int, duration: float, is_hook: bool = False) -> str:
    """Build restrained cinematic camera motion plus edge-safe animated graphics.

    Each shot uses a distinct pan direction and speed. Thin corner brackets,
    a secondary soft sweep, and tiny edge particles add polish without captions,
    logos, fake animal motion, or graphics across the centre subject area.
    """
    zoom_step = 0.00115 if is_hook else (0.00062 + (shot_index % 3) * 0.00008)
    max_zoom = 1.105 if is_hook else 1.055
    pan_phase = (shot_index % 4) * 1.570796
    pan_x = "iw/2-(iw/zoom/2)+sin(on/38+" + format(pan_phase, ".3f") + ")*14"
    pan_y = "ih/2-(ih/zoom/2)+cos(on/47+" + format(pan_phase, ".3f") + ")*10"
    sweep_speed = 520 if is_hook else 360 + (shot_index % 3) * 55
    sweep_alpha = "0.085" if is_hook else "0.045"
    secondary_speed = 285 + (shot_index % 4) * 24
    particle_phase = (shot_index * 137) % 700
    # Graphics stay close to frame edges; the animal and story action remain unobstructed.
    return (
        "zoompan=z='min(zoom+" + format(zoom_step, ".5f") + "," + format(max_zoom, ".3f") +
        ")':x='" + pan_x + "':y='" + pan_y + "':d=1:s=1080x1920:fps=30,"
        "drawbox=x='mod(t*" + str(sweep_speed) + "+" + str((shot_index * 173) % 900) +
        ",1320)-120':y=0:w=72:h=ih:color=0xF6BE4A@" + sweep_alpha + ":t=fill,"
        "drawbox=x='mod(t*" + str(secondary_speed) + "+" + str((shot_index * 97) % 1080) +
        ",1320)-120':y=0:w=18:h=ih:color=0xFFFFFF@0.025:t=fill,"
        "drawbox=x=20:y=24:w=82:h=3:color=0xF6BE4A@0.16:t=fill,"
        "drawbox=x=20:y=24:w=3:h=82:color=0xF6BE4A@0.16:t=fill,"
        "drawbox=x=978:y=24:w=82:h=3:color=0xF6BE4A@0.16:t=fill,"
        "drawbox=x=1057:y=24:w=3:h=82:color=0xF6BE4A@0.16:t=fill,"
        "drawbox=x=20:y=1893:w=82:h=3:color=0xF6BE4A@0.12:t=fill,"
        "drawbox=x=20:y=1814:w=3:h=82:color=0xF6BE4A@0.12:t=fill,"
        "drawbox=x=978:y=1893:w=82:h=3:color=0xF6BE4A@0.12:t=fill,"
        "drawbox=x=1057:y=1814:w=3:h=82:color=0xF6BE4A@0.12:t=fill,"
        "drawbox=x='24+mod(t*9+" + str(particle_phase) +
        ",34)':y='mod(t*42+" + str(particle_phase) +
        ",ih-120)+60':w=3:h=3:color=0xFFE7B0@0.10:t=fill,"
        "drawbox=x='iw-60-mod(t*7+" + str(particle_phase // 2) +
        ",30)':y='mod(t*31+" + str(particle_phase + 211) +
        ",ih-120)+60':w=2:h=2:color=0xFFFFFF@0.09:t=fill"
    )


def build_adaptive_visual_shots(clips: List[str], work_dir: str) -> List[str]:
    """
    Prepare up to eight independently verified scenes.
    Prefer live-action footage; accept a reviewed image-motion scene only when
    it was generated from a distinct CC0/public-domain photograph.
    """
    if len(clips) < MIN_VERIFIED_VISUAL_SCENES:
        raise RuntimeError(
            "Visual Edit Quality Gate: " + str(MIN_VERIFIED_VISUAL_SCENES) +
            " distinct verified visual scenes are required; only " +
            str(len(clips)) + " passed the live-action/image-motion gates. No repeated stills are allowed."
        )

    def duration_of(path: str) -> float:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, text=True, check=True
        )
        value = float(probe.stdout.strip())
        if value < 1.70:
            raise RuntimeError("Adaptive edit rejected a verified source clip shorter than 1.70 seconds.")
        return value

    selected = clips[:8]
    shot_paths: List[str] = []
    image_motion_count = 0
    live_action_count = 0
    for index, source in enumerate(selected):
        source_meta = VERIFIED_CLIP_METADATA.get(os.path.abspath(source), {})
        if source_meta.get("visual_type") == "image_motion":
            image_duration = duration_of(source)
            if image_duration < 3.5:
                raise RuntimeError("Image-Motion Quality Gate: scene is shorter than 3.5 seconds.")
            shot_paths.append(source)
            image_motion_count += 1
            continue
        source_duration = duration_of(source)
        live_action_count += 1
        live_duration = min(4.20, source_duration - 0.08)
        if live_duration < 1.60:
            raise RuntimeError("Adaptive edit rejected a source clip too short for a readable action shot.")
        start_at = 0.05 if index == 0 else min(0.25, max(0.0, source_duration - live_duration))
        output = os.path.join(work_dir, "adaptive_live_" + str(index) + ".mp4")
        motion_filter = build_story_motion_filter(index, live_duration, is_hook=(index == 0))
        vf = (
            _source_enhancement_filter(source) +
            ",scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
            "crop=1080:1920," + motion_filter +
            ",eq=gamma=1.10:contrast=1.04:saturation=1.07:brightness=0.008,"
            "setsar=1,format=yuv420p"
        )
        subprocess.run(
            ["ffmpeg", "-y", "-threads", "2", "-ss", format(start_at, ".3f"), "-i", source,
             "-t", format(live_duration, ".3f"), "-vf", vf, "-an", "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS), output],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180
        )
        if not os.path.exists(output) or os.path.getsize(output) < 20 * 1024:
            raise RuntimeError("Adaptive live-action shot failed output validation.")
        shot_paths.append(output)
        VERIFIED_CLIP_METADATA[os.path.abspath(output)] = dict(
            VERIFIED_CLIP_METADATA.get(os.path.abspath(source), {})
        )

    if len(shot_paths) < MIN_VERIFIED_VISUAL_SCENES:
        raise RuntimeError("Visual Quality Gate: fewer than " + str(MIN_VERIFIED_VISUAL_SCENES) + " verified moving shots survived editing.")
    print(
        "Adaptive visual edit assembled " + str(len(shot_paths)) +
        " verified scenes (" + str(live_action_count) + " live-action, " +
        str(image_motion_count) + " image-motion); no repeated-frame padding."
    )
    return shot_paths

def allocate_story_shot_durations(source_limits: List[float], priorities: List[float], target_total: float, minimum: float = 0.80) -> List[float]:
    """Allocate screen time by story importance while respecting every source clip's real duration."""
    if not source_limits or len(source_limits) != len(priorities):
        raise ValueError("Shot allocation requires matching non-empty source and priority lists.")
    if any(limit < minimum for limit in source_limits):
        raise ValueError("A source clip is shorter than the minimum usable shot duration.")
    if any(weight <= 0 for weight in priorities):
        raise ValueError("Shot priorities must be positive.")
    capacity = sum(source_limits)
    floor_total = minimum * len(source_limits)
    if target_total < floor_total - 1e-6 or target_total > capacity + 1e-6:
        raise ValueError("Requested edit duration is outside verified shot capacity.")
    durations = [minimum] * len(source_limits)
    remaining = target_total - floor_total
    active = set(range(len(source_limits)))
    while active and remaining > 1e-7:
        weight_sum = sum(priorities[i] for i in active)
        saturated = [
            i for i in active
            if source_limits[i] - durations[i] <= remaining * priorities[i] / weight_sum + 1e-9
        ]
        if not saturated:
            for i in active:
                durations[i] += remaining * priorities[i] / weight_sum
            remaining = 0.0
            break
        for i in saturated:
            extra = max(0.0, source_limits[i] - durations[i])
            durations[i] += extra
            remaining -= extra
            active.remove(i)
    if remaining > 1e-5:
        raise RuntimeError("Could not distribute the requested timeline across verified clips.")
    return durations


def build_cinematic_stitch(clips: List[str], total_dur: float, work_dir: str) -> str:
    """Build an action-first edit; shorten to verified footage capacity without looping or stretching."""
    if len(clips) < MIN_VERIFIED_VISUAL_SCENES:
        raise RuntimeError("Visual Edit Quality Gate: at least " + str(MIN_VERIFIED_VISUAL_SCENES) + " unique relevant clips are required.")

    transition = SHOT_TRANSITION_SECONDS
    source_limits = []
    for clip in clips:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", clip],
            capture_output=True, text=True, check=True
        )
        try:
            source_duration = float(probe.stdout.strip())
        except (TypeError, ValueError):
            raise RuntimeError("Visual Edit Quality Gate: could not read source duration: " + clip)
        usable_duration = source_duration - 0.05
        if usable_duration < 0.80:
            raise RuntimeError(
                "Visual Edit Quality Gate: verified source clip is shorter than 0.85 seconds; "
                "fetch another usable shot instead of stretching it: " + clip
            )
        source_limits.append(usable_duration)

    # Xfade overlaps adjacent shots, so source shots must add up to the target
    # duration plus the overlap time. Allocate evenly, then redistribute time
    # from short sources to longer ones instead of failing on a fixed timeline.
    target_shot_total = total_dur + transition * (len(clips) - 1)
    capacity_total = sum(source_limits)
    usable_capacity = capacity_total - transition * (len(clips) - 1)
    if usable_capacity < MIN_SHORT_DURATION - 0.01:
        raise RuntimeError(
            "Visual Edit Quality Gate: verified scene capacity is below the 20-second minimum "
            f"({usable_capacity:.2f}s). Fetch more verified footage; do not loop or stretch."
        )
    if target_shot_total > capacity_total:
        total_dur = usable_capacity
        target_shot_total = total_dur + transition * (len(clips) - 1)
        print(f"Adaptive duration: reducing edit to {total_dur:.2f}s to match verified footage capacity.")

    # Give the opening hook, high-motion actions, and final payoff more screen time.
    # Every allocation remains bounded by the verified source clip's actual duration.
    priorities = []
    action_weights = {"jump": 0.30, "leap": 0.30, "run": 0.25, "chase": 0.30,
                      "splash": 0.30, "swim": 0.20, "play": 0.18, "catch": 0.28,
                      "pounce": 0.28, "fetch": 0.20, "climb": 0.18, "fly": 0.18,
                      "flap": 0.12, "roll": 0.12, "spin": 0.12, "nudge": 0.10}
    for index, clip in enumerate(clips):
        metadata = VERIFIED_CLIP_METADATA.get(os.path.abspath(clip), {})
        action = str(metadata.get("visible_action", "")).lower()
        action_bonus = sum(value for word, value in action_weights.items()
                           if re.search(r"\b" + re.escape(word) + r"s?\b", action))
        priority = 1.0 + min(0.65, action_bonus)
        if index == 0:
            priority += 0.30  # immediate visual hook
        if index == len(clips) - 1:
            priority += 0.25  # closing payoff / emotional resolution
        priorities.append(priority)
    shot_durations = allocate_story_shot_durations(
        source_limits, priorities, target_shot_total, minimum=0.80
    )

    inputs, filters = [], []
    for i, (clip, shot_duration) in enumerate(zip(clips, shot_durations)):
        inputs.extend(["-i", clip])
        filters.append(
            "[" + str(i) + ":v]trim=duration=" + format(shot_duration, ".3f") +
            ",scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,setsar=1,settb=AVTB,setpts=PTS-STARTPTS,fps=30,format=yuv420p[v" + str(i) + "]"
        )
    previous = "v0"
    elapsed = shot_durations[0]
    for i in range(1, len(clips)):
        label = "xf" + str(i)
        offset = max(0.0, elapsed - transition)
        transition_style = ("fade", "smoothleft", "wipeleft", "dissolve")[(i - 1) % 4]
        filters.append(
            "[" + previous + "][v" + str(i) + "]xfade=transition=" + transition_style +
            ":duration=" + format(transition, ".3f") + ":offset=" + format(offset, ".3f") + "[" + label + "]"
        )
        print("Story-continuity cut " + str(i) + ": " + transition_style +
              " (" + format(transition, ".2f") + "s)")
        elapsed += shot_durations[i] - transition
        previous = label
    output = os.path.join(work_dir, "stitched.mp4")
    filters.append("[" + previous + "]trim=duration=" + format(total_dur, ".2f") + ",setpts=PTS-STARTPTS[vfinal]")
    subprocess.run(
        ["ffmpeg", "-y", "-threads", "2", *inputs, "-filter_complex", ";".join(filters),
         "-map", "[vfinal]", "-an", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "21", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-t", format(total_dur, ".2f"), output],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    print("Adaptive shot timeline: " + " | ".join(format(d, ".2f") + "s" for d in shot_durations))
    return output

def build_master_video(clips: List[str], voice_wav: str, subs: List[Dict], thumb_jpg: str,
                       mood: str, out_mp4: str, work_dir: str, story_seed: str = "",
                       character_dialogue: str = ""):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", voice_wav],
        capture_output=True, text=True, check=True
    )
    voice_dur = max(1.0, float(probe.stdout.strip()))
    if voice_dur > MAX_SHORT_DURATION - 3.0:
        raise RuntimeError(
            f"Duration Quality Gate: narration alone is {voice_dur:.2f}s; narration must leave at least three seconds of visual payoff within the 24-second maximum."
        )
    # Aim for a natural narration-led runtime, bounded to 20–24 seconds and the
    # actual verified source capacity. Never loop, freeze, or stretch source footage.
    desired_dur = min(MAX_SHORT_DURATION, max(MIN_SHORT_DURATION, voice_dur + 3.0))
    edit_shots = build_adaptive_visual_shots(clips, work_dir)
    footage_capacity = usable_footage_capacity(edit_shots)
    if footage_capacity < MIN_SHORT_DURATION:
        raise RuntimeError(
            f"Duration Quality Gate: only {footage_capacity:.2f}s of verified visual scenes are available; "
            "at least 20 seconds are required. Search for more verified clips or image-motion scenes."
        )
    total_dur = min(desired_dur, footage_capacity)
    if voice_dur > total_dur:
        raise RuntimeError(
            f"Duration Quality Gate: narration ({voice_dur:.2f}s) is longer than the footage-supported "
            f"edit ({total_dur:.2f}s). Regenerate a shorter narration; do not cut off the voiceover."
        )
    print(f"Final target duration: {total_dur:.2f}s (allowed range {MIN_SHORT_DURATION:.0f}–{MAX_SHORT_DURATION:.0f}s).")

    sub_mov = build_subtitle_track(subs, voice_dur, work_dir)
    full_logo = load_clean_logo_image()
    outro_png = os.path.join(work_dir, "branded_outro_overlay.png")
    build_branded_outro_overlay(full_logo, outro_png)
    bgm_wav = build_dynamic_bgm(
        total_dur, voice_dur, mood, work_dir, story_seed=story_seed
    )
    dialogue_wav = generate_character_dialogue(character_dialogue, total_dur, work_dir)
    animal_sound_files = download_open_licensed_animal_sounds(story_seed, work_dir, max_sounds=3)
    animal_sound_wav = build_animal_sound_track(animal_sound_files, total_dur, work_dir)

    # Story-first cinematic edit; soundtrack generation and mixing below are unchanged.
    stitched_mp4 = build_cinematic_stitch(edit_shots, total_dur, work_dir)

    outro_start = max(0.0, total_dur - OUTRO_DURATION)
    filters = [
        "[0:v]format=yuv420p[v0]",
        f"[3:v]format=rgba,fade=t=in:st={outro_start:.2f}:d=0.30:alpha=1[endlogo]",
        f"[v0][endlogo]overlay=0:0:enable='between(t,{outro_start:.2f},{total_dur:.2f})'[v1]",
        "[v1]null[v_out]",  # Keep story footage clean: no burned-in subtitles or UI.
        f"[1:a]apad,atrim=duration={total_dur:.2f}[voice]",
        f"[4:a]loudnorm=I=-25:TP=-9:LRA=7,volume={BGM_VOICE_VOLUME:.3f},afade=t=out:st={max(0.0,total_dur-0.8):.2f}:d=0.75[music]",
        "[5:a]volume=0.65[character]",
        "[6:a]volume=0.90[animal]",
        "[voice][character][music][animal]amix=inputs=4:duration=first:dropout_transition=0:weights='1.0 0.65 0.90 0.95',loudnorm=I=-14:TP=-1.5:LRA=11[a_out]"
    ]

    subprocess.run(
        [
            "ffmpeg", "-y", "-threads", "2",
            "-i", stitched_mp4,
            "-i", voice_wav,
            "-i", sub_mov,
            "-loop", "1", "-t", f"{total_dur:.2f}", "-i", outro_png,
            "-i", bgm_wav,
            "-i", dialogue_wav,
            "-i", animal_sound_wav,
            "-filter_complex", ";".join(filters),
            "-map", "[v_out]", "-map", "[a_out]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-r", str(FPS), "-t", f"{total_dur:.2f}", out_mp4
        ],
        check=True
    )
    gc.collect()


def validate_rendered_video(video_path: str) -> None:
    """Check final video geometry, timing, audio presence, and mix headroom."""
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", video_path],
        capture_output=True, text=True, check=True
    )
    media = json.loads(probe.stdout)
    streams = media.get("streams", [])
    video = next((x for x in streams if x.get("codec_type") == "video"), None)
    audio = next((x for x in streams if x.get("codec_type") == "audio"), None)
    if not video or not audio:
        raise RuntimeError("Render Quality Gate: final MP4 must contain both video and audio.")
    if (video.get("width"), video.get("height")) != (VIDEO_WIDTH, VIDEO_HEIGHT):
        raise RuntimeError("Render Quality Gate: output must be vertical 1080x1920.")
    if video.get("r_frame_rate") != "30/1":
        raise RuntimeError(f"Render Quality Gate: expected 30 FPS, got {video.get('r_frame_rate')}.")
    duration = float(media.get("format", {}).get("duration", 0) or 0)
    if duration < MIN_SHORT_DURATION or duration > MAX_SHORT_DURATION:
        raise RuntimeError(
            f"Render Quality Gate: duration must be {MIN_SHORT_DURATION:.0f}–{MAX_SHORT_DURATION:.0f} seconds; got {duration:.2f}s."
        )

    measured = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", video_path, "-vn", "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True, check=True
    ).stderr
    mean_match = re.search(r"mean_volume:\s*(-?[0-9.]+) dB", measured)
    peak_match = re.search(r"max_volume:\s*(-?[0-9.]+) dB", measured)
    if not mean_match or not peak_match:
        raise RuntimeError("Audio Quality Gate: unable to measure final audio levels.")
    mean_db, peak_db = float(mean_match.group(1)), float(peak_match.group(1))
    if mean_db < -28:
        raise RuntimeError(f"Audio Quality Gate: final mix is too quiet (mean {mean_db:.1f} dB).")
    if peak_db > -0.1:
        raise RuntimeError(f"Audio Quality Gate: final mix risks clipping (peak {peak_db:.1f} dB).")


def upload_release(video_path: str, thumb_path: str, row_num: int, title: str) -> Tuple[str, str]:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise RuntimeError("GITHUB_TOKEN missing.")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    rel = requests.post(
        f"https://api.github.com/repos/{GITHUB_REPO}/releases",
        headers=headers,
        json={"tag_name": f"furora-row-{row_num}-{int(time.time())}", "name": f"Furora Row {row_num}: {title[:55]}"},
        timeout=30
    )
    rel.raise_for_status()
    rdata = rel.json()
    up_url = rdata["upload_url"].split("{")[0]

    with open(video_path, "rb") as vf:
        v_up = requests.post(
            f"{up_url}?name={os.path.basename(video_path)}",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"},
            data=vf, timeout=120
        )
    v_up.raise_for_status()

    if os.path.exists(thumb_path):
        with open(thumb_path, "rb") as tf:
            requests.post(
                f"{up_url}?name={os.path.basename(thumb_path)}",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"},
                data=tf, timeout=60
            ).raise_for_status()

    return str(rdata["id"]), v_up.json()["browser_download_url"]


def send_telegram_preview(video_path: str, thumb_path: str, row_num: int, title: str, mood: str) -> Tuple[str, str]:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    safe_title = html.escape(title)
    safe_mood = html.escape(mood)
    caption = (
        f"🐾 <b>Furora Haven Video Ready!</b>\n\n"
        f"📌 <b>Title:</b> {safe_title}\n"
        f"🎭 <b>Mood:</b> {safe_mood}\n"
        f"📊 <b>Row:</b> {row_num}\n\n"
        f"• <b>Approve:</b> দৈনিক লিমিট ও পিক স্লট অনুযায়ী পাবলিশ হবে\n"
        f"• <b>Force Now:</b> লিমিট ওভাররাইড করে ইনস্ট্যান্ট পাবলিশ হবে"
    )
    markup = json.dumps({
        "inline_keyboard": [
            [
                {"text": "✅ Approve (Queue)", "callback_data": f"APPROVE_{row_num}"},
                {"text": "⚡ Force Now", "callback_data": f"FORCE_{row_num}"}
            ],
            [
                {"text": "⏰ Schedule", "callback_data": f"SCHEDULE_{row_num}"},
                {"text": "🔄 Regen", "callback_data": f"REGEN_{row_num}"},
                {"text": "❌ Reject", "callback_data": f"REJECT_{row_num}"}
            ]
        ]
    })
    files = {"video": open(video_path, "rb")}
    if os.path.exists(thumb_path):
        files["thumbnail"] = open(thumb_path, "rb")
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendVideo",
            data={"chat_id": chat_id, "caption": caption, "parse_mode": "HTML", "reply_markup": markup},
            files=files, timeout=120
        ).json()
    finally:
        for f in files.values():
            f.close()
    if not resp.get("ok"):
        raise RuntimeError(f"Telegram sendVideo failed: {resp}")
    msg = resp["result"]
    return str(msg.get("video", {}).get("file_id", "")), str(msg["message_id"])


def recover_pending_telegram_approvals(sheet, rows: List[List[str]], col: Dict[str, int]) -> int:
    """
    Retry Telegram approval delivery for rows whose MP4 is already released but
    whose Telegram message ID was never saved. This runs before new generation,
    so an old completed release is never regenerated just because Telegram failed.
    """
    required = ("Status", "Video Status", "Release ID", "Video URL", "Telegram Message ID")
    if any(name not in col for name in required):
        print("FURORA_TELEGRAM_RECOVERY_SKIPPED reason=missing_columns")
        return 0

    def value(row: List[str], name: str) -> str:
        index = col[name] - 1
        return str(row[index] or "").strip() if len(row) > index else ""

    for row_num in range(2, len(rows) + 1):
        row = rows[row_num - 1]
        status = value(row, "Status").upper()
        video_status = value(row, "Video Status").upper()
        release_id = value(row, "Release ID")
        video_url = value(row, "Video URL")
        message_id = value(row, "Telegram Message ID")
        if status not in ("ERROR", "PENDING_APPROVAL") or video_status not in ("FAILED", "COMPLETED"):
            continue
        if not release_id or not video_url or message_id:
            continue
        # Only retry trusted HTTPS GitHub Release assets belonging to this repo.
        trusted_prefix = "https://github.com/" + GITHUB_REPO + "/releases/download/"
        if not video_url.startswith(trusted_prefix):
            print(f"FURORA_TELEGRAM_RECOVERY_SKIPPED row={row_num} reason=untrusted_release_url")
            continue

        title_col = col.get("Shorts Title")
        mood_col = col.get("Content Mood")
        title = str(row[title_col - 1] or "").strip() if title_col and len(row) >= title_col else "Furora Haven Animal Story"
        mood = str(row[mood_col - 1] or "").strip() if mood_col and len(row) >= mood_col else "emotional_bond"
        delivered_id = ""
        delivery_method = ""

        try:
            with tempfile.TemporaryDirectory(prefix=f"furora_telegram_recovery_{row_num}_") as tmp:
                video_path = os.path.join(tmp, f"furora_row_{row_num}.mp4")
                last_download_error = None
                for attempt in range(1, 4):
                    try:
                        with requests.get(video_url, stream=True, timeout=(15, 90)) as response:
                            response.raise_for_status()
                            with open(video_path, "wb") as output:
                                for chunk in response.iter_content(chunk_size=1024 * 1024):
                                    if chunk:
                                        output.write(chunk)
                        if os.path.getsize(video_path) < 100_000:
                            raise RuntimeError("Downloaded release MP4 is unexpectedly small.")
                        last_download_error = None
                        break
                    except Exception as exc:
                        last_download_error = exc
                        if os.path.exists(video_path):
                            os.remove(video_path)
                        if attempt < 3:
                            time.sleep(attempt * 3)
                if last_download_error:
                    raise RuntimeError("Release MP4 download failed: " + str(last_download_error)[:300])

                try:
                    _, delivered_id = send_telegram_preview(video_path, "", row_num, title, mood)
                    delivery_method = "video_preview"
                except Exception as preview_error:
                    print(f"FURORA_TELEGRAM_VIDEO_PREVIEW_RETRY_FAILED row={row_num}: {str(preview_error)[:250]}")
                    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
                    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
                    markup = json.dumps({
                        "inline_keyboard": [
                            [
                                {"text": "✅ Approve (Queue)", "callback_data": f"APPROVE_{row_num}"},
                                {"text": "⚡ Force Now", "callback_data": f"FORCE_{row_num}"}
                            ],
                            [
                                {"text": "⏰ Schedule", "callback_data": f"SCHEDULE_{row_num}"},
                                {"text": "🔄 Regen", "callback_data": f"REGEN_{row_num}"},
                                {"text": "❌ Reject", "callback_data": f"REJECT_{row_num}"}
                            ]
                        ]
                    })
                    fallback_error = None
                    for attempt in range(1, 4):
                        try:
                            fallback = requests.post(
                                f"https://api.telegram.org/bot{token}/sendMessage",
                                data={
                                    "chat_id": chat_id,
                                    "text": (
                                        f"🐾 <b>Furora Haven Video Ready — Row {row_num}</b>\\n\\n"
                                        "ভিডিওটি GitHub Release-এ সংরক্ষিত আছে। Telegram video preview পাঠানো যায়নি; নিচের লিংক থেকে দেখুন।\\n"
                                        f"🎬 <a href=\"{html.escape(video_url, quote=True)}\">ভিডিওটি দেখুন</a>\\n\\n"
                                        "নিচের বাটন দিয়ে Approve / Schedule করতে পারবেন।"
                                    ),
                                    "parse_mode": "HTML",
                                    "reply_markup": markup
                                },
                                timeout=(10, 25)
                            )
                            fallback.raise_for_status()
                            data = fallback.json()
                            if not data.get("ok"):
                                raise RuntimeError("Telegram sendMessage returned ok=false.")
                            delivered_id = str(data["result"]["message_id"])
                            delivery_method = "release_link"
                            fallback_error = None
                            break
                        except Exception as exc:
                            fallback_error = exc
                            if attempt < 3:
                                time.sleep(attempt * 4)
                    if fallback_error:
                        raise RuntimeError("Telegram video preview and approval-link delivery both failed: " + str(fallback_error)[:350])

            # Persist only after Telegram confirms delivery; failed notifications remain retryable.
            sheet.update_cell(row_num, col["Telegram Message ID"], delivered_id)
            sheet.update_cell(row_num, col["Video Status"], "COMPLETED")
            sheet.update_cell(row_num, col["Status"], "PENDING_APPROVAL")
            last_error_col = col.get("Last Error")
            if last_error_col:
                sheet.update_cell(row_num, last_error_col, "")
            print(f"FURORA_TELEGRAM_APPROVAL_RECOVERED row={row_num} method={delivery_method} message_id={delivered_id}")
            return 1
        except Exception as exc:
            last_error_col = col.get("Last Error")
            if last_error_col:
                sheet.update_cell(row_num, last_error_col, "Telegram approval notification pending; will retry automatically: " + str(exc)[:650])
            print(f"FURORA_TELEGRAM_APPROVAL_RETRY_PENDING row={row_num}: {str(exc)[:400]}")
            # One pending row per run avoids monopolizing the generator's time budget.
            return 0
    return 0


def main():
    sheet = get_google_sheet()
    headers = [str(h).strip() for h in sheet.row_values(1)]
    col = {h: i + 1 for i, h in enumerate(headers)}
    # Add the optional dialogue field without requiring a manual sheet edit.
    if "Character Dialogue" not in col:
        sheet.add_cols(1)
        col["Character Dialogue"] = len(headers) + 1
        sheet.update_cell(1, col["Character Dialogue"], "Character Dialogue")
    rows = sheet.get_all_values()

    # Repair completed releases whose Telegram approval message was not delivered.
    # This runs before selecting a new SCRIPT_READY story and never regenerates an MP4.
    recover_pending_telegram_approvals(sheet, rows, col)

    status_idx = col.get("Status")
    if not status_idx:
        raise RuntimeError("'Status' column missing in Furora_Queue.")

    target_row = None
    row_data = None
    requested_row = os.environ.get("FURORA_TARGET_ROW", "").strip()
    if requested_row:
        try:
            requested_row_num = int(requested_row)
        except ValueError:
            raise RuntimeError("FURORA_TARGET_ROW must be a positive queue row number.")
        if requested_row_num < 2 or requested_row_num > len(rows):
            raise RuntimeError(f"Requested retry row {requested_row_num} does not exist.")
        candidate = rows[requested_row_num - 1]
        current_status = candidate[status_idx - 1].strip().upper() if len(candidate) >= status_idx else ""
        if current_status == "PROCESSING":
            # GitHub may time out/cancel a runner before Python can execute its
            # exception handler, leaving this exact row stuck in PROCESSING.
            # Workflow concurrency serializes generator runs, so a new run can
            # safely recover it only when no release was already created.
            release_id_col = col.get("Release ID")
            video_url_col = col.get("Video URL")
            release_id = str(candidate[release_id_col - 1]).strip() if release_id_col and len(candidate) >= release_id_col else ""
            video_url = str(candidate[video_url_col - 1]).strip() if video_url_col and len(candidate) >= video_url_col else ""
            if release_id or video_url:
                print(f"FURORA_ROW_NOT_READY row={requested_row_num} status=PROCESSING reason=existing_release")
                print("A release already exists for this interrupted row; refusing to create a duplicate video.")
                return
            sheet.update_cell(requested_row_num, status_idx, "SCRIPT_READY")
            candidate[status_idx - 1] = "SCRIPT_READY"
            video_status_col = col.get("Video Status")
            if video_status_col:
                sheet.update_cell(requested_row_num, video_status_col, "PENDING")
            last_error_col = col.get("Last Error")
            if last_error_col:
                sheet.update_cell(requested_row_num, last_error_col, "Recovered after an interrupted GitHub Actions run; same locked story will be retried.")
            print(f"FURORA_RECOVERED_STALE_PROCESSING row={requested_row_num}")
            current_status = "SCRIPT_READY"
        if current_status != "SCRIPT_READY":
            print(f"FURORA_ROW_NOT_READY row={requested_row_num} status={current_status or 'BLANK'}")
            print("No video was generated. Use the Telegram Retry button to create a fresh, originality-checked story for ERROR rows.")
            return
        target_row, row_data = requested_row_num, candidate
    else:
        for idx in range(2, len(rows) + 1):
            r = rows[idx - 1]
            if len(r) >= status_idx and r[status_idx - 1].strip() == "SCRIPT_READY":
                target_row, row_data = idx, r
                break

    if not target_row:
        print("FURORA_NO_WORK_PENDING")
        print("No SCRIPT_READY row found; no video was generated.")
        return

    def cell_val(name: str, default: str = "") -> str:
        c = col.get(name)
        if not c or len(row_data) < c:
            return default
        return str(row_data[c - 1] or "").strip()

    def set_val(name: str, val: str):
        c = col.get(name)
        if c:
            sheet.update_cell(target_row, c, val)

    set_val("Status", "PROCESSING")
    set_val("Video Status", "GENERATING")

    try:
        raw_title = cell_val("Shorts Title", "Sweet Animal Moment")
        raw_script = cell_val("Voiceover Script")
        raw_kw = cell_val("Pixabay Keywords", "cute puppy playing")
        mood = cell_val("Content Mood", "emotional_bond") or "emotional_bond"
        character_dialogue = cell_val("Character Dialogue", "")

        # The Apps Script originality-approved story is immutable from this point onward.
        title = raw_title or "Furora Haven Animal Story"
        script = raw_script
        keywords = raw_kw or "animal wildlife, animal playing"
        if not script or not cell_val("Story ID"):
            raise RuntimeError("Story Lock Gate: Story ID and locked voiceover are required; refusing to invent a replacement story.")
        safe_title, safe_script, safe_keywords = enforce_content_safety(title, script, keywords)
        if (safe_title != title or safe_script != script or safe_keywords != keywords):
            raise RuntimeError("Story Lock Gate: safety sanitizer would alter approved story text; review the queued story instead of silently rewriting it.")
        validate_story_quality(title, script, keywords)
        mood = "heartwarming"
        character_dialogue = cell_val("Character Dialogue", "")

        # Append a lock column without reordering or rewriting existing Queue columns.
        lock_col = col.get("Story Lock SHA256")
        if not lock_col:
            lock_col = len(sheet.row_values(1)) + 1
            if lock_col > sheet.col_count:
                sheet.add_cols(lock_col - sheet.col_count)
            sheet.update_cell(1, lock_col, "Story Lock SHA256")
            col["Story Lock SHA256"] = lock_col
        lock_values = [cell_val("Story ID"), cell_val("Story Topic"), title, script,
                       cell_val("Action & Visual Prompts"), keywords, cell_val("Creative Style")]
        canonical_lock = json.dumps([str(v or "").replace("\r\n", "\n").replace("\r", "\n") for v in lock_values], ensure_ascii=False, separators=(",", ":"))
        lock_hash = hashlib.sha256(canonical_lock.encode("utf-8")).hexdigest()
        stored_lock = str(sheet.cell(target_row, lock_col).value or "").strip()
        if stored_lock and stored_lock != lock_hash:
            raise RuntimeError("Story Lock Gate: queued story changed after lock creation; refusing to render altered content.")
        if not stored_lock:
            sheet.update_cell(target_row, lock_col, lock_hash)

        with tempfile.TemporaryDirectory() as work_dir:
            mp4_out = os.path.join(work_dir, f"furora_row_{target_row}.mp4")
            jpg_out = os.path.join(work_dir, f"thumb_row_{target_row}.jpg")
            # The former needed=6 requirement blocked stories with scarce but verified stock footage.
            clips = download_safe_animal_clips(
                keywords, work_dir, needed=1,
                script_context=f"{title} {cell_val('Story Topic', '')} {script} {cell_val('Action & Visual Prompts')}"
            )
            clips = order_clips_for_retention(clips, cell_val("Action & Visual Prompts"))
            vo_wav, sub_segs = generate_english_voiceover(script, work_dir)
            create_thumbnail(title, clips[0], jpg_out, work_dir)
            build_master_video(
                clips, vo_wav, sub_segs, jpg_out, mood, mp4_out, work_dir,
                story_seed=title + " " + script, character_dialogue=character_dialogue
            )
            validate_rendered_video(mp4_out)
            fingerprint_sheet = ensure_visual_fingerprint_sheet(sheet.spreadsheet)
            save_video_fingerprints(fingerprint_sheet, cell_val("Story ID"), clips, mp4_out)

            rel_id, rel_url = upload_release(mp4_out, jpg_out, target_row, title)
            # Persist the release identity immediately. If the runner is killed
            # while Telegram is uploading, a rerun must not create a duplicate release.
            set_val("Release ID", rel_id)
            set_val("Video URL", rel_url)
            preview_warning = ""
            tg_vid, tg_msg = "", ""
            try:
                tg_vid, tg_msg = send_telegram_preview(mp4_out, jpg_out, target_row, title, mood)
                print(f"Telegram video preview delivered for row {target_row}.")
            except Exception as preview_error:
                # The MP4 and release are already safely persisted. A Telegram
                # transport failure must never turn a completed render into ERROR
                # or cause a duplicate release on the next scheduled run.
                preview_warning = "Video generated and released; Telegram video preview failed: " + str(preview_error)[:500]
                print("Telegram video preview failed after release upload: " + str(preview_error)[:300])
                try:
                    fallback_markup = json.dumps({
                        "inline_keyboard": [
                            [
                                {"text": "✅ Approve (Queue)", "callback_data": f"APPROVE_{target_row}"},
                                {"text": "⚡ Force Now", "callback_data": f"FORCE_{target_row}"}
                            ],
                            [
                                {"text": "⏰ Schedule", "callback_data": f"SCHEDULE_{target_row}"},
                                {"text": "🔄 Regen", "callback_data": f"REGEN_{target_row}"},
                                {"text": "❌ Reject", "callback_data": f"REJECT_{target_row}"}
                            ]
                        ]
                    })
                    fallback = requests.post(
                        f"https://api.telegram.org/bot{os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()}/sendMessage",
                        data={
                            "chat_id": os.environ.get("TELEGRAM_CHAT_ID", "").strip(),
                            "text": (
                                f"🐾 <b>Furora Haven Video Ready — Row {target_row}</b>\n\n"
                                "ভিডিওটি তৈরি ও GitHub Release-এ সংরক্ষিত হয়েছে। Telegram video preview পাঠানো যায়নি।\n"
                                f"🎬 <a href=\"{html.escape(rel_url, quote=True)}\">ভিডিওটি এখানে দেখুন</a>\n\n"
                                "নিচের বাটন দিয়ে Approve / Schedule করতে পারবেন।"
                            ),
                            "parse_mode": "HTML",
                            "reply_markup": fallback_markup
                        },
                        timeout=25
                    )
                    fallback.raise_for_status()
                    fallback_data = fallback.json()
                    if not fallback_data.get("ok"):
                        raise RuntimeError("Telegram did not accept the release-link fallback.")
                    tg_msg = str(fallback_data["result"]["message_id"])
                    print(f"Telegram release-link fallback delivered for row {target_row}.")
                except Exception as fallback_error:
                    preview_warning += " | Telegram release-link fallback also failed: " + str(fallback_error)[:250]
                    print("Telegram release-link fallback failed: " + str(fallback_error)[:250])

            set_val("Telegram Video File ID", tg_vid)
            set_val("Telegram Message ID", tg_msg)
            set_val("Video Status", "COMPLETED")
            set_val("Status", "PENDING_APPROVAL")
            set_val("Last Error", preview_warning)
            print(f"FURORA_VIDEO_GENERATED row={target_row} release_id={rel_id}")
            if preview_warning:
                print(f"FURORA_TELEGRAM_PREVIEW_PENDING row={target_row}")
            print(f"Row {target_row} generated successfully.")
    except Exception as e:
        set_val("Status", "ERROR")
        set_val("Video Status", "FAILED")
        set_val("Last Error", str(e)[:900])
        error_text = str(e)
        retryable_clip_error = (
            "Visual Quality Gate" in error_text and
            any(term in error_text.lower() for term in ("verified clips", "verified clip", "matching footage", "insufficient", "image-motion", "video or image-motion"))
        )
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        if retryable_clip_error:
            if token and chat_id:
                try:
                    message = (
                        "⚠️ <b>Furora Haven: matching video clips পাওয়া যায়নি</b>\\n\\n"
                        f"📌 Row: <b>{target_row}</b>\\n"
                        "আগের ব্যর্থ story lock অপরিবর্তিত থাকবে; Retry চাপলে নতুন, footage-feasible ও originality-checked story তৈরি করে নতুন Shorts বানানো হবে।\\n"
                        "সর্বোচ্চ ৫টি manual retry অনুমোদিত।"
                    )
                    markup = json.dumps({"inline_keyboard": [[
                        {"text": "🔁 Retry & Find Better Clips", "callback_data": f"RETRY_{target_row}"},
                        {"text": "🛑 Stop", "callback_data": f"STOPRETRY_{target_row}"}
                    ]]})
                    response = requests.post(
                        f"https://api.telegram.org/bot{token}/sendMessage",
                        data={"chat_id": chat_id, "text": message, "parse_mode": "HTML", "reply_markup": markup},
                        timeout=20
                    )
                    response.raise_for_status()
                    if not response.json().get("ok"):
                        raise RuntimeError("Telegram did not accept the retry notification.")
                except Exception as notify_error:
                    print("Retry notification failed: " + str(notify_error)[:240])
            # A strict visual-gate rejection is an expected safe stop, not a broken
            # runner. Keep the Queue row ERROR and expose a distinct outcome marker;
            # the workflow summary must still say no video was generated.
            print(f"FURORA_VISUAL_RETRY_REQUIRED row={target_row}")
            return
        raise


if __name__ == "__main__":
    main()

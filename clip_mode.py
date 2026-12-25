#!/usr/bin/env python3
"""Private Telegram-to-FFmpeg Clip Mode worker. Source clips are never committed or released."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
import requests

BOT=os.environ["TELEGRAM_BOT_TOKEN"]
CHAT=os.environ["TELEGRAM_CHAT_ID"]
API=f"https://api.telegram.org/bot{BOT}"
MAX_BYTES=20*1024*1024

def tg(method, **data):
    r=requests.post(f"{API}/{method}", data=data, timeout=60)
    r.raise_for_status(); payload=r.json()
    if not payload.get("ok"): raise RuntimeError(f"Telegram {method} failed: {payload}")
    return payload["result"]

def main():
    batch=os.environ.get("CLIP_BATCH_ID","unknown")
    items=json.loads(os.environ["CLIP_FILES_JSON"])
    if not 1 <= len(items) <= 5: raise ValueError("Clip Mode accepts 1–5 videos per batch.")
    with tempfile.TemporaryDirectory(prefix="furora-clip-") as td:
        root=Path(td); rendered=[]
        for i,item in enumerate(items,1):
            meta=tg("getFile",file_id=item["file_id"])
            rel=meta.get("file_path","")
            if not rel: raise RuntimeError(f"Telegram did not return a file path for clip {i}.")
            src=root/f"source_{i}.mp4"
            with requests.get(f"https://api.telegram.org/file/bot{BOT}/{rel}",stream=True,timeout=90) as response:
                response.raise_for_status()
                total=0
                with src.open("wb") as out:
                    for chunk in response.iter_content(1024*1024):
                        if chunk:
                            total+=len(chunk)
                            if total>MAX_BYTES: raise ValueError(f"Clip {i} exceeds Telegram Bot API's 20 MB download limit.")
                            out.write(chunk)
            probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=nw=1:nk=1",str(src)],capture_output=True,text=True,check=True)
            duration=float(probe.stdout.strip() or 0)
            if duration<=0 or duration>12.5: raise ValueError(f"Clip {i} duration is {duration:.1f}s; maximum supported is 12 seconds.")
            out=root/f"clip_{i}.mp4"
            vf="scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,eq=contrast=1.04:saturation=1.05:brightness=0.01,unsharp=5:5:0.35:3:3:0.15"
            subprocess.run(["ffmpeg","-y","-i",str(src),"-vf",vf,"-af","loudnorm=I=-16:TP=-1.5:LRA=11","-c:v","libx264","-preset","veryfast","-crf","20","-c:a","aac","-b:a","160k","-movflags","+faststart",str(out)],check=True,capture_output=True)
            rendered.append(out)
        final=root/"furora_clip_preview.mp4"
        if len(rendered)==1:
            final.write_bytes(rendered[0].read_bytes())
        else:
            listing=root/"concat.txt"
            listing.write_text("\n".join("file '"+p.as_posix()+"'" for p in rendered),encoding="utf-8")
            subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(listing),"-c","copy","-movflags","+faststart",str(final)],check=True,capture_output=True)
        caption=("🎬 Furora Haven Clip Mode preview\n"
                 f"Batch: {batch}\n"
                 f"Clips: {len(rendered)}\n"
                 "Please review the edit. This preview is not published.")
        with final.open("rb") as video:
            r=requests.post(f"{API}/sendVideo",data={"chat_id":CHAT,"caption":caption,"supports_streaming":"true"},files={"video":("furora_clip_preview.mp4",video,"video/mp4")},timeout=180)
            r.raise_for_status()
            payload=r.json()
            if not payload.get("ok"): raise RuntimeError(f"Telegram preview upload failed: {payload}")
        print(f"FURORA_CLIP_PREVIEW_SENT batch={batch} clips={len(rendered)}")
if __name__=="__main__":
    try: main()
    except Exception as exc:
        msg=f"Clip Mode failed safely: {str(exc)[:700]}"
        try: tg("sendMessage",chat_id=CHAT,text=msg)
        finally: raise

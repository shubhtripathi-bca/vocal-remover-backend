import os
import shutil
import subprocess
import uuid
from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

app = FastAPI()

# Allow Vercel frontend to connect
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = "/tmp/vocal_remover"
os.makedirs(BASE_DIR, exist_ok=True)

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}

@app.get("/")
def home():
    return {"status": "AI Vocal Remover API is running!"}

@app.post("/remove-vocals")
async def remove_vocals(file: UploadFile = File(...)):
    job_id = str(uuid.uuid4())
    job_dir = os.path.join(BASE_DIR, job_id)
    os.makedirs(job_dir, exist_ok=True)

    ext = os.path.splitext(file.filename)[1].lower()
    is_video = ext in VIDEO_EXTS
    input_path = os.path.join(job_dir, f"input{ext}")

    with open(input_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    try:
        # 1. Extract audio from video (or convert audio to wav)
        audio_input = os.path.join(job_dir, "audio.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-i", input_path, "-vn", "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2", audio_input],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

        # 2. Run Demucs AI to separate vocals and background music (no_vocals)
        out_dir = os.path.join(job_dir, "separated")
        subprocess.run(
            ["demucs", "--two-stems=vocals", "-n", "htdemucs", "-o", out_dir, audio_input],
            check=True
        )

        no_vocals_path = os.path.join(out_dir, "htdemucs", "audio", "no_vocals.wav")

        if is_video:
            # 3a. Merge background music back into the original video
            final_output = os.path.join(job_dir, f"karaoke_{job_id}.mp4")
            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-i", input_path,
                    "-i", no_vocals_path,
                    "-c:v", "copy",
                    "-c:a", "aac",
                    "-map", "0:v:0",
                    "-map", "1:a:0",
                    "-shortest",
                    final_output
                ],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            media_type = "video/mp4"
            download_name = "background_music_video.mp4"
        else:
            # 3b. Convert background music to clean MP3
            final_output = os.path.join(job_dir, f"karaoke_{job_id}.mp3")
            subprocess.run(
                ["ffmpeg", "-y", "-i", no_vocals_path, "-b:a", "192k", final_output],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            media_type = "audio/mpeg"
            download_name = "background_music.mp3"

        return FileResponse(final_output, media_type=media_type, filename=download_name)

    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

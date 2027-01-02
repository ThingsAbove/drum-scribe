from __future__ import annotations

import json
import shutil
import threading
import uuid
from pathlib import Path
from typing import Dict, Optional

import numpy as np
import soundfile as sf
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.grid import (
    DEFAULT_THRESHOLDS,
    Chart,
    estimate_bpm,
    peaks_from_activations,
    quantize_hits,
    choose_downbeat,
    infer_time_signature,
    infer_time_signature_changes,
)
from app.notation import hit_counts, write_midi, write_musicxml
from app.pipeline import separate_drums, track_beats, transcribe_drums

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "jobs"
STATIC = ROOT / "static"
ALLOWED = {"wav", "mp3", "flac", "ogg"}


def optional_bpm(value: Optional[str]) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    bpm = float(text)
    if bpm < 40 or bpm > 240:
        raise HTTPException(status_code=400, detail="BPM must be between 40 and 240")
    return bpm


app = FastAPI(title="Drum Scribe")
jobs: Dict[str, dict] = {}
worker_lock = threading.Lock()


def set_job(job_id: str, **changes) -> None:
    job = jobs[job_id]
    job.update(changes)
    job["updated_at"] = job.get("updated_at")


def process_job(job_id: str) -> None:
    with worker_lock:
        job = jobs[job_id]
        directory = Path(job["directory"])
        source = Path(job["source"])
        drums = directory / "drums.wav"
        no_drums = directory / "no-drums.wav"
        activations_path = directory / "activations.npy"
        chart_path = directory / "chart.json"

        try:
            set_job(job_id, stage="separate", progress="Loading HTDemucs and isolating drums")
            separate_drums(
                source,
                drums,
                lambda message: set_job(job_id, progress=message),
                no_drums_destination=no_drums,
            )
            drums_flac = directory / "drums.flac"
            drum_audio, sample_rate = sf.read(str(drums), always_2d=True)
            sf.write(str(drums_flac), drum_audio, sample_rate, format="FLAC")

            set_job(job_id, stage="transcribe", progress="Loading ADTOF and transcribing hits")
            activations = transcribe_drums(drums, lambda message: set_job(job_id, progress=message))
            np.save(activations_path, activations)

            set_job(job_id, stage="engrave", progress="Tracking beats and quantizing hits")
            beat_times, duration = track_beats(source)
            np.save(directory / "beats.npy", beat_times)
            job["duration"] = duration
            job["auto_bpm"] = estimate_bpm(beat_times)

            requantize_job(job_id)
            set_job(job_id, stage="done", progress="Complete")
        except Exception as exc:
            set_job(job_id, stage="error", progress=str(exc), error=str(exc))


def requantize_job(job_id: str) -> None:
    job = jobs[job_id]
    directory = Path(job["directory"])
    activations = np.load(directory / "activations.npy")
    beat_times = np.load(directory / "beats.npy")

    sensitivity = float(job.get("sensitivity", 1.0))
    bpm_override = job.get("bpm_override")
    bpm = float(bpm_override) if bpm_override not in (None, "") else estimate_bpm(beat_times)
    rotate = int(job.get("rotation", 0))
    downbeat = choose_downbeat(beat_times, bpm, rotate)

    peaks = peaks_from_activations(activations, sensitivity=sensitivity)
    time_signature = infer_time_signature(
        beat_times,
        peaks=peaks,
        bpm=bpm,
        downbeat=downbeat,
    )
    time_signature_changes = infer_time_signature_changes(
        beat_times,
        peaks=peaks,
        bpm=bpm,
        downbeat=downbeat,
        starting_signature=time_signature,
    )
    chart = quantize_hits(
        peaks,
        bpm=bpm,
        downbeat=downbeat,
        duration=float(job["duration"]),
        time_signature=time_signature,
        time_signature_changes=time_signature_changes,
    )

    title = job.get("title") or "Drums"
    write_musicxml(chart, str(directory / "score.musicxml"), title=title)
    write_midi(chart, str(directory / "drums.mid"))

    metadata = {
        "bpm": chart.bpm,
        "auto_bpm": job.get("auto_bpm"),
        "downbeat": chart.downbeat,
        "duration": chart.duration,
        "bar_starts": chart.bar_starts(),
        "time_signature": "{}/{}".format(chart.time_signature[0], chart.time_signature[1]),
        "time_signature_changes": {
            str(slot): "{}/{}".format(signature[0], signature[1])
            for slot, signature in chart.time_signature_changes.items()
        },
        "hit_counts": hit_counts(chart),
        "start_slot": chart.start_slot,
        "end_slot": chart.end_slot,
        "rotation": rotate,
        "sensitivity": sensitivity,
    }
    (directory / "chart.json").write_text(json.dumps(metadata), encoding="utf-8")
    job["chart"] = metadata


@app.post("/api/jobs")
async def create_job(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    sensitivity: float = Form(1.0),
    bpm: Optional[str] = Form(None),
    rotation: int = Form(0),
):
    suffix = (Path(file.filename or "upload").suffix.lower().lstrip("."))
    if suffix not in ALLOWED:
        raise HTTPException(status_code=400, detail="Accepted formats: wav, mp3, flac, ogg")

    job_id = uuid.uuid4().hex
    directory = DATA / job_id
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / ("original." + suffix)
    with source.open("wb") as output:
        shutil.copyfileobj(file.file, output)

    jobs[job_id] = {
        "id": job_id,
        "stage": "queued",
        "progress": "Waiting for the transcription worker",
        "directory": str(directory),
        "source": str(source),
        "title": title or Path(file.filename or "Drums").stem,
        "sensitivity": min(3.0, max(0.25, sensitivity)),
        "bpm_override": optional_bpm(bpm),
        "rotation": min(3, max(0, rotation)),
        "duration": None,
        "auto_bpm": None,
        "chart": None,
        "error": None,
    }

    thread = threading.Thread(target=process_job, args=(job_id,), daemon=True)
    thread.start()
    return public_job(job_id)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    return public_job(job_id)


@app.post("/api/jobs/{job_id}/requantize")
def requantize(job_id: str, sensitivity: float = Form(1.0), bpm: Optional[str] = Form(None), rotation: int = Form(0)):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    job = jobs[job_id]
    if job["stage"] != "done":
        raise HTTPException(status_code=409, detail="The initial transcription is not complete")
    job["sensitivity"] = min(3.0, max(0.25, sensitivity))
    job["bpm_override"] = optional_bpm(bpm)
    job["rotation"] = min(3, max(0, rotation))
    requantize_job(job_id)
    return public_job(job_id)


@app.get("/api/jobs/{job_id}/files/{name}")
def job_file(job_id: str, name: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    allowed = {"drums.wav", "no-drums.wav", "drums.flac", "drums.mid", "score.musicxml", "original.wav", "original.mp3", "original.flac", "original.ogg"}
    if name not in allowed:
        raise HTTPException(status_code=404, detail="File not found")
    path = Path(jobs[job_id]["directory"]) / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path)


def public_job(job_id: str):
    job = jobs[job_id]
    source = Path(job["source"])
    return {
        "id": job_id,
        "stage": job["stage"],
        "progress": job["progress"],
        "title": job["title"],
        "duration": job["duration"],
        "auto_bpm": job["auto_bpm"],
        "chart": job["chart"],
        "error": job["error"],
        "source_name": source.name,
        "files": {
            "original": "/api/jobs/{}/files/{}".format(job_id, source.name),
            "drums": "/api/jobs/{}/files/drums.wav".format(job_id),
            "no_drums": "/api/jobs/{}/files/no-drums.wav".format(job_id),
            "drums_export": "/api/jobs/{}/files/drums.flac".format(job_id),
            "midi": "/api/jobs/{}/files/drums.mid".format(job_id),
            "musicxml": "/api/jobs/{}/files/score.musicxml".format(job_id),
        },
    }


if STATIC.exists():
    app.mount("/", StaticFiles(directory=str(STATIC), html=True), name="static")

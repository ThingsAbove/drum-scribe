---
name: Drum notation web app
overview: "Build a local web app on the existing Python  `.env` virtualenv: HTDemucs isolates the drum stem, ADTOF transcribes kit hits, and the browser shows standard 4/4 drum notation aligned to the song."
todos:

  - id: pipeline
    content: Implement HTDemucs separation, ADTOF activations, and 4/4 16th beat grid
    status: in_progress
  - id: notation
    content: Engrave standard two-voice drum MusicXML and GM MIDI
    status: pending
  - id: web
    content: "FastAPI job API plus static UI: upload, progress, staff, playback, downloads, requantize"
    status: pending
  - id: tests
    content: Unit-test quantization and notation; document run steps in README
    status: pending
isProject: false
---

# Drum notation from a song

Local web app in this empty repo, run with the existing [.env](.env) interpreter (`Python 3.10`). Upload a song, isolate drums with Hybrid Transformer Demucs, transcribe hits, and show standard percussion notation in the browser, lined up with playback.

HTDemucs only separates a single drum stem. A second model, [ADTOF-pytorch](https://github.com/xavriley/ADTOF-pytorch), turns that stem into five classes: kick, snare, hi-hat, tom, cymbal. The chart will not distinguish open vs closed hi-hat, ride vs crash, or high/mid/floor tom. The UI will say so.



## Pipeline

```mermaid
flowchart LR
  upload[Upload audio] --> demucs[HTDemucs htdemucs]
  demucs --> drums[drums.wav]
  drums --> adtof[ADTOF Frame_RNN]
  adtof --> activations[5 class activations]
  upload --> beats[librosa beat track]
  beats --> grid[4/4 16th grid]
  activations --> grid
  grid --> score[MusicXML plus MIDI]
  score --> ui[Staff playback downloads]
```

- **Separate.** `demucs.api.Separator(model="htdemucs", shifts=1, overlap=0.25)`. One forward pass returns all four stems; keep `drums` and write `drums.wav` at the model sample rate. Shifts stay at 1 so a song finishes in roughly a few minutes on CPU, faster on Metal.
- **Transcribe.** Load ADTOF once, run at 100 fps, and save the raw activation curves. Peak-picking is separate from inference so sensitivity can change without re-running either model.
- **Grid.** `librosa.beat.beat_track` on the original mix. BPM is the median inter-beat interval, not librosa's quantized tempo. Bars are groups of 4 beats in 4/4. Hits snap to the nearest 16th. Empty slots become rests. Two voices: kick stems down, hands (snare, hats, tom, cymbal) stems up.
- **Notation.** music21 percussion clef, standard drum-set positions: bass drum in the bottom space, snare in the middle, hi-hat as an X above the staff, one tom line, cymbals as an X on the top line. Also write a GM drum MIDI (channel 10: kick 36, snare 38, closed hat 42, mid tom 47, crash 49).

Optional form fields, applied at quantize time: tempo override, and a 0–3 beat downbeat rotation so bar lines can be nudged when beat 1 is guessed wrong. Default is auto tempo and 4/4.

## App

- [app/main.py](app/main.py) — FastAPI. `POST /api/jobs` accepts wav, mp3, flac, ogg. One background worker so the models are not loaded twice. `GET /api/jobs/{id}` returns stage (`separate`, `transcribe`, `engrave`, `done`, `error`). `POST /api/jobs/{id}/requantize` re-picks peaks and rewrites the score from cached activations.
- [app/pipeline.py](app/pipeline.py) — model load, separation, ADTOF, beat grid.
- [app/notation.py](app/notation.py) — activations to notes, MusicXML, MIDI.
- [static/](static/) — one page: file picker, progress, original vs drum-stem playback, OpenSheetMusicDisplay rendering the MusicXML, current bar highlighted from the audio clock, downloads for `drums.wav`, `drums.mid`, and `score.musicxml`. PDF is the browser print view of the staff (no LilyPond).
- Job files live under `data/jobs/` (gitignored). Models stay hot in the worker process after the first song.

## Setup

- [requirements.txt](requirements.txt)  Install only into `.env`.
- [.gitignore](.gitignore) ignores `.env`, `data/`, and caches.
- [README.md](README.md) documents `source .env/bin/activate`, `uvicorn app.main:app`, and the five-class notation limit.
- Tests cover grid snapping, voice split, and MusicXML note positions with synthetic hits. They do not download model weights.

First separation downloads the HTDemucs checkpoint (about 80 MB) into the torch/demucs cache.

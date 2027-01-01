# Drum Scribe

A local FastAPI web app that separates drums with HTDemucs, transcribes five drum classes with ADTOF, quantizes hits to a 4/4 16th-note grid, and shows a MusicXML drum chart in the browser.

## Setup

Use Python 3.14 on macOS and Windows. Do not reuse an older virtual environment:

```sh
python3.14 -m venv .env
source .env/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Verify the environment before installing:

```sh
python --version
python -m pip --version
```

Both commands must show Python 3.14 and its virtual-environment pip path.

Open `http://127.0.0.1:8000`. The browser accepts WAV, MP3, FLAC, and OGG uploads.

### Stop or restart the server

To stop Uvicorn, press `Ctrl+C` in the terminal running `uvicorn app.main:app --reload`.

If reload is unavailable or you see `Address already in use` (port 8000), stop the process using that port:

```sh
lsof -ti :8000 | xargs kill
```

Then start the server again:

```sh
uvicorn app.main:app --reload
```

HTDemucs downloads its roughly 80 MB checkpoint on the first separation. ADTOF uses the weights packaged or resolved by `adtof-pytorch`. Processing is intentionally single-worker: models remain loaded between jobs in the server process.

## Features

- Original and isolated drum-stem audio playback
- OpenSheetMusicDisplay percussion staff rendering
- GM drum MIDI and downloadable MusicXML
- Sensitivity, tempo override, and 0–3 beat downbeat rotation controls
- Browser print/PDF view
- Playback Controls (Spacebar start/stop), (B jump back 5 seconds), (T go to top)

## Sensitivity slider

The Sensitivity slider controls how aggressively ADTOF peak detection identifies drum hits before they are quantized onto the 16th-note grid.

- Lower values require stronger, more distinct hits and reduce the number of detected notes.
- The default `1.0×` is a balanced starting point.
- Higher values lower the detection thresholds, making the transcription more sensitive and potentially adding quieter or false hits.

Use the Re-quantize sensitivity slider to adjust an existing transcription without re-running source separation.

## Notation limits

The chart has only five classes: kick, snare, hi-hat, tom, and cymbal. It cannot distinguish open from closed hi-hats, ride from crash cymbals, or high/mid/floor toms.

## Tests

Model weights are not downloaded by the unit tests:

```sh
pytest -q
```

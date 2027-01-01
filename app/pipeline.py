"""HTDemucs separation, ADTOF transcription, and beat tracking."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable, Optional, Tuple

import numpy as np

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

Progress = Callable[[str], None]

_lock = threading.Lock()
_separator = None
_adtof = None
_device: Optional[str] = None


def torch_device() -> str:
    global _device
    if _device:
        return _device
    import torch

    requested = os.environ.get("DRUMSCRIBE_DEVICE", "cpu").strip().lower()
    if requested == "cuda" and torch.cuda.is_available():
        _device = "cuda"
    elif requested == "mps" and torch.backends.mps.is_available():
        _device = "mps"
    else:
        _device = "cpu"
    return _device


def _patch_adtof_unions() -> None:
    """ADTOF annotates with X | Y, which Python 3.9 evaluates at import."""
    import importlib.util

    spec = importlib.util.find_spec("adtof_pytorch")
    if spec is None or not spec.origin:
        raise ImportError("adtof_pytorch is not installed")
    package = Path(spec.origin).parent
    for path in package.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "from __future__ import annotations" in text:
            continue
        path.write_text("from __future__ import annotations\n" + text, encoding="utf-8")


def _import_adtof():
    import sys

    try:
        import adtof_pytorch
    except TypeError as exc:
        if "|" not in str(exc) and "operand" not in str(exc):
            raise
        _patch_adtof_unions()
        for name in list(sys.modules):
            if name == "adtof_pytorch" or name.startswith("adtof_pytorch."):
                del sys.modules[name]
        import adtof_pytorch
    return adtof_pytorch


def get_separator():
    global _separator
    with _lock:
        if _separator is not None:
            return _separator
        from demucs.pretrained import get_model

        device = torch_device()
        model = get_model("htdemucs")
        try:
            model.to(device)
        except Exception:
            device = "cpu"
            model.to(device)
        model.eval()
        _separator = (model, device)
        return _separator


def get_adtof():
    global _adtof
    with _lock:
        if _adtof is not None:
            return _adtof
        adtof_pytorch = _import_adtof()
        import torch

        model = adtof_pytorch.create_frame_rnn_model(adtof_pytorch.calculate_n_bins())
        model.eval()
        weights = adtof_pytorch.get_default_weights_path()
        if not weights or not Path(weights).exists():
            raise FileNotFoundError("ADTOF weights were not packaged with adtof_pytorch")
        model = adtof_pytorch.load_pytorch_weights(model, weights, strict=False)
        device = torch_device()
        try:
            model.to(device)
        except Exception:
            device = "cpu"
            model.to(device)
        _adtof = (model, device, adtof_pytorch)
        return _adtof


def separate_drums(
    source: Path,
    destination: Path,
    on_progress: Optional[Progress] = None,
    no_drums_destination: Optional[Path] = None,
) -> None:
    """Run HTDemucs and write the drum stem plus an optional drum-stripped mix."""
    if on_progress:
        on_progress("Loading HTDemucs ({})".format(torch_device()))
    separator = get_separator()
    if on_progress:
        on_progress("Isolating the drum stem")
    destination.parent.mkdir(parents=True, exist_ok=True)

    import soundfile as sf
    import torch
    from demucs.apply import apply_model

    model, device = separator
    waveform, sample_rate = sf.read(str(source), always_2d=True)
    waveform = torch.from_numpy(waveform.T.astype("float32"))
    if sample_rate != model.samplerate:
        from torchaudio.functional import resample

        waveform = resample(waveform, sample_rate, model.samplerate)
    if waveform.shape[0] == 1:
        waveform = waveform.repeat(2, 1)
    elif waveform.shape[0] > 2:
        waveform = waveform[:2]

    try:
        sources = apply_model(
            model,
            waveform.unsqueeze(0).to(device),
            shifts=1,
            split=True,
            overlap=0.25,
            progress=False,
            device=device,
        )
    except Exception:
        if device == "cpu":
            raise
        global _separator, _device
        with _lock:
            _separator = None
            _device = "cpu"
        model, device = get_separator()
        sources = apply_model(
            model,
            waveform.unsqueeze(0).to(device),
            shifts=1,
            split=True,
            overlap=0.25,
            progress=False,
            device=device,
        )

    drums_index = model.sources.index("drums")
    drums = sources[0, drums_index].detach().cpu().numpy().T
    sf.write(str(destination), drums, model.samplerate)
    if no_drums_destination is not None:
        no_drums = sum(
            sources[0, index].detach().cpu()
            for index, name in enumerate(model.sources)
            if name != "drums"
        ).numpy().T
        no_drums_destination.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(no_drums_destination), no_drums, model.samplerate)


def transcribe_drums(drums_wav: Path, on_progress: Optional[Progress] = None) -> np.ndarray:
    """Return ADTOF activations with shape (frames, 5) at 100 fps."""
    if on_progress:
        on_progress("Loading the drum transcription model")
    model, device, adtof_pytorch = get_adtof()
    import torch

    if on_progress:
        on_progress("Transcribing kick, snare, tom, hi-hat, and cymbals")
    features = adtof_pytorch.load_audio_for_model(str(drums_wav))
    features = features.to(device)
    with torch.no_grad():
        prediction = model(features).detach().cpu().numpy()
    return np.asarray(prediction[0], dtype=np.float32)


def track_beats(source: Path) -> Tuple[np.ndarray, float]:
    """Beat times (seconds) and duration of the original mix."""
    import librosa

    audio, sample_rate = librosa.load(str(source), sr=22050, mono=True)
    _tempo, beat_times = librosa.beat.beat_track(
        y=audio, sr=sample_rate, units="time", trim=False
    )
    duration = float(len(audio) / sample_rate)
    return np.asarray(beat_times, dtype=np.float64), duration

import numpy as np

from app.grid import (
    NotePeakPickingProcessor,
    estimate_bpm,
    peaks_from_activations,
    quantize_hits,
)


def test_estimate_bpm_median_interbeat_interval():
    beats = np.arange(0.0, 8.0, 0.5)
    assert abs(estimate_bpm(beats) - 120.0) < 0.1


def test_peak_picker_combines_close_hits():
    activation = np.zeros(100, dtype=np.float32)
    activation[20] = 0.9
    activation[21] = 0.8
    peaks = NotePeakPickingProcessor(threshold=0.2, fps=100, combine=0.02).process(activation)
    assert peaks == [0.2]


def test_quantize_snap_and_voice_classes():
    peaks = {
        "kick": [0.01, 0.51],
        "snare": [0.26],
        "tom": [],
        "hihat": [0.0],
        "cymbal": [],
    }
    chart = quantize_hits(peaks, bpm=120.0, downbeat=0.0, duration=4.0)
    assert chart.slots[0] == ["kick", "hihat"]
    assert chart.slots[2] == ["snare"]
    assert chart.slots[4] == ["kick"]


def test_activation_shape_is_validated():
    try:
        peaks_from_activations(np.zeros((10, 4)))
    except ValueError as exc:
        assert "shape" in str(exc)
    else:
        raise AssertionError("Expected ValueError")

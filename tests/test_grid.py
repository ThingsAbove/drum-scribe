import numpy as np

from app.grid import (
    Chart,
    NotePeakPickingProcessor,
    estimate_bpm,
    peaks_from_activations,
    quantize_hits,
    infer_time_signature,
    infer_time_signature_changes,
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


def test_quantize_honors_time_signature_and_change():
    chart = quantize_hits(
        {"kick": [0.0, 1.0]},
        bpm=120.0,
        downbeat=0.0,
        duration=4.0,
        time_signature=(3, 4),
        time_signature_changes={12: (4, 4)},
    )
    assert chart.time_signature == (3, 4)
    assert chart.time_signature_changes == {12: (4, 4)}
    assert Chart.slots_per_bar((3, 4)) == 12


def test_infer_time_signature_accepts_numpy_beat_times():
    beat_times = np.arange(0.0, 8.0, 0.5)
    assert infer_time_signature(beat_times) == (4, 4)


def test_infer_ten_eighth_starting_meter():
    peaks = {
        "kick": [slot * 0.125 for slot in (0, 20, 40)],
        "hihat": [slot * 0.125 for slot in (0, 6, 12, 16, 20, 26, 32, 36, 40, 46, 52, 56)],
    }
    bpm = 120.0
    assert infer_time_signature(
        np.arange(0.0, 10.0, 0.5),
        peaks=peaks,
        bpm=bpm,
        downbeat=0.0,
    ) == (10, 8)


def test_infer_ten_eighth_to_four_four_change():
    peaks = {
        "kick": [slot * 0.125 for slot in (0, 20, 40, 48, 64, 72, 80)],
        "hihat": [
            slot * 0.125
            for slot in (0, 6, 12, 16, 20, 26, 32, 36, 40, 48, 64, 80)
        ],
    }
    changes = infer_time_signature_changes(
        np.arange(0.0, 20.0, 0.5),
        peaks=peaks,
        bpm=120.0,
        downbeat=0.0,
        starting_signature=(10, 8),
    )
    assert changes.get(40) == (4, 4)


def test_activation_shape_is_validated():
    try:
        peaks_from_activations(np.zeros((10, 4)))
    except ValueError as exc:
        assert "shape" in str(exc)
    else:
        raise AssertionError("Expected ValueError")

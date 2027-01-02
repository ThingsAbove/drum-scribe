"""Beat grid, peak picking, and hit quantization. No model imports."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np

# ADTOF Frame_RNN class order and the authors' peak-picking thresholds.
CLASSES: Sequence[str] = ("kick", "snare", "tom", "hihat", "cymbal")
DEFAULT_THRESHOLDS: Sequence[float] = (0.22, 0.24, 0.32, 0.22, 0.30)
FPS = 100
SLOTS_PER_BAR = 16
BEATS_PER_BAR = 4


@dataclass
class Chart:
    """Sixteenth-note grid aligned so slot 0 is beat 1."""

    bpm: float
    downbeat: float
    duration: float
    start_slot: int
    end_slot: int
    slots: Dict[int, List[str]] = field(default_factory=dict)
    time_signature: Tuple[int, int] = (BEATS_PER_BAR, 4)
    time_signature_changes: Dict[int, Tuple[int, int]] = field(default_factory=dict)

    @property
    def sixteenth(self) -> float:
        return 60.0 / self.bpm / 4.0

    def slot_time(self, slot: int) -> float:
        return self.downbeat + slot * self.sixteenth

    def bar_count(self) -> int:
        if not self.time_signature_changes:
            slots = self.slots_per_bar(self.time_signature)
            if slots <= 0:
                return 0
            return max(0, (self.end_slot - self.start_slot + slots - 1) // slots)
        count = 0
        slot = self.start_slot
        signature = self.time_signature
        while slot < self.end_slot:
            slots = self.slots_per_bar(self.time_signature_changes.get(slot, signature))
            count += 1
            slot += slots
            signature = self.time_signature_changes.get(slot, signature)
        return count

    def bar_starts(self) -> List[float]:
        starts: List[float] = []
        slot = self.start_slot
        signature = self.time_signature
        while slot < self.end_slot:
            starts.append(self.slot_time(slot))
            slots = self.slots_per_bar(self.time_signature_changes.get(slot, signature))
            slot += slots
            signature = self.time_signature_changes.get(slot, signature)
        return starts

    @staticmethod
    def slots_per_bar(signature: Tuple[int, int]) -> int:
        numerator, denominator = signature
        if denominator <= 0:
            return SLOTS_PER_BAR
        quarter_slots = 16 // BEATS_PER_BAR
        return int(round(numerator * 4.0 / denominator * quarter_slots))


def estimate_bpm(beat_times: Iterable[float], fallback: float = 120.0) -> float:
    """BPM from the median inter-beat gap, ignoring outliers."""
    times = np.asarray(list(beat_times), dtype=np.float64)
    if times.size < 2:
        return float(fallback)
    intervals = np.diff(times)
    intervals = intervals[intervals > 1e-3]
    if intervals.size == 0:
        return float(fallback)
    median = float(np.median(intervals))
    good = intervals[np.abs(intervals - median) < 0.15 * median]
    chosen = float(np.mean(good)) if good.size >= 4 else median
    if chosen <= 1e-3:
        return float(fallback)
    bpm = 60.0 / chosen
    return float(min(240.0, max(40.0, bpm)))


def choose_downbeat(beat_times: Sequence[float], bpm: float, rotate: int) -> float:
    """Time of beat 1. `rotate` nudges the bar line by 0–3 detected beats."""
    rotate = int(rotate) % BEATS_PER_BAR
    times = [float(t) for t in beat_times]
    if not times:
        return rotate * (60.0 / bpm)
    index = rotate if rotate < len(times) else 0
    return times[index]


class NotePeakPickingProcessor:
    """madmom-style peak picker used by ADTOF (fps frames, times in seconds)."""

    def __init__(
        self,
        threshold: float,
        fps: int = FPS,
        pre_avg: float = 0.1,
        post_avg: float = 0.01,
        pre_max: float = 0.02,
        post_max: float = 0.01,
        combine: float = 0.02,
    ) -> None:
        self.threshold = float(threshold)
        self.fps = int(fps)
        self.pre_avg = float(pre_avg)
        self.post_avg = float(post_avg)
        self.pre_max = float(pre_max)
        self.post_max = float(post_max)
        self.combine = float(combine)

    def _moving_average(self, values: np.ndarray, win_left: int, win_right: int) -> np.ndarray:
        if win_left <= 0 and win_right <= 0:
            return values
        kernel = np.ones(win_left + 1 + win_right, dtype=np.float32)
        kernel /= kernel.size
        padded = np.pad(values, (win_left, win_right), mode="edge")
        return np.convolve(padded, kernel, mode="valid").astype(np.float32, copy=False)

    def _local_maxima(self, values: np.ndarray, win_left: int, win_right: int) -> np.ndarray:
        if win_left <= 0 and win_right <= 0:
            return values
        size = win_left + 1 + win_right
        padded = np.pad(values, (win_left, win_right), mode="edge")
        windows = np.stack([padded[k : k + len(values)] for k in range(size)], axis=0)
        return windows.max(axis=0)

    def process(self, activation: np.ndarray) -> List[float]:
        act = np.asarray(activation, dtype=np.float32).reshape(-1)
        pre_avg_frames = int(round(self.pre_avg * self.fps))
        post_avg_frames = int(round(self.post_avg * self.fps))
        if pre_avg_frames > 0 or post_avg_frames > 0:
            average = self._moving_average(act, pre_avg_frames, post_avg_frames)
            processed = np.maximum(0.0, act - average)
        else:
            processed = act

        pre_max_frames = int(round(self.pre_max * self.fps))
        post_max_frames = int(round(self.post_max * self.fps))
        if pre_max_frames > 0 or post_max_frames > 0:
            window_max = self._local_maxima(processed, pre_max_frames, post_max_frames)
            is_peak = (processed >= window_max) & (processed >= self.threshold)
        else:
            is_peak = processed >= self.threshold

        peak_indices = np.where(is_peak)[0]
        if peak_indices.size == 0:
            return []

        combine_frames = max(1, int(round(self.combine * self.fps)))
        kept: List[int] = []
        group = [int(peak_indices[0])]
        for idx in peak_indices[1:]:
            if int(idx) - group[-1] <= combine_frames:
                group.append(int(idx))
            else:
                kept.append(int(max(group, key=lambda i: processed[i])))
                group = [int(idx)]
        kept.append(int(max(group, key=lambda i: processed[i])))
        return [i / float(self.fps) for i in kept]


def peaks_from_activations(activations: np.ndarray, sensitivity: float = 1.0) -> Dict[str, List[float]]:
    """Pick onset times per class. Sensitivity above 1 lowers the thresholds."""
    curves = np.asarray(activations, dtype=np.float32)
    if curves.ndim != 2 or curves.shape[1] != len(CLASSES):
        raise ValueError("activations must have shape (frames, 5)")
    sensitivity = float(min(3.0, max(0.25, sensitivity)))
    peaks: Dict[str, List[float]] = {}
    for index, name in enumerate(CLASSES):
        threshold = DEFAULT_THRESHOLDS[index] / sensitivity
        picker = NotePeakPickingProcessor(threshold=threshold, fps=FPS)
        peaks[name] = picker.process(curves[:, index])
    return peaks


def _align_start(slot: int) -> int:
    return slot - (slot % SLOTS_PER_BAR)


def _align_end(last_slot: int) -> int:
    end = last_slot + 1
    remainder = end % SLOTS_PER_BAR
    if remainder == 0:
        return end
    return end + (SLOTS_PER_BAR - remainder)


def quantize_hits(
    peaks: Dict[str, List[float]],
    bpm: float,
    downbeat: float,
    duration: float,
    time_signature: Tuple[int, int] = (4, 4),
    time_signature_changes: Optional[Mapping[int, Tuple[int, int]]] = None,
) -> Chart:
    """Snap onset times to the nearest 16th. One hit per class per slot."""
    bpm = float(min(240.0, max(40.0, bpm)))
    duration = float(max(0.0, duration))
    downbeat = float(downbeat)
    sixteenth = 60.0 / bpm / 4.0

    if duration <= sixteenth:
        start_slot, end_slot = 0, Chart.slots_per_bar(time_signature)
    else:
        first = int(np.floor((0.0 - downbeat) / sixteenth + 1e-9))
        last = int(np.floor((duration - downbeat) / sixteenth - 1e-9))
        if last < first:
            last = first
        bar_slots = Chart.slots_per_bar(time_signature)
        start_slot = first - (first % bar_slots)
        end_slot = last + 1
        remainder = end_slot % bar_slots
        if remainder:
            end_slot += bar_slots - remainder

    chart = Chart(
        bpm=bpm,
        downbeat=downbeat,
        duration=duration,
        start_slot=start_slot,
        end_slot=end_slot,
        time_signature=time_signature,
        time_signature_changes=dict(time_signature_changes or {}),
    )
    for name in CLASSES:
        for onset in peaks.get(name, []):
            slot = int(np.round((float(onset) - downbeat) / sixteenth))
            if slot < start_slot or slot >= end_slot:
                continue
            bucket = chart.slots.setdefault(slot, [])
            if name not in bucket:
                bucket.append(name)
    return chart


def infer_time_signature(
    beat_times: Optional[Sequence[float]] = None,
    peaks: Optional[Mapping[str, Sequence[float]]] = None,
    bpm: Optional[float] = None,
    downbeat: Optional[float] = None,
) -> Tuple[int, int]:
    """Infer a starting common meter from beats and onset positions.

    The result is intentionally conservative: unusual meters need evidence at
    repeated bar boundaries, otherwise 4/4 remains the safest default.
    """
    times = np.asarray([] if beat_times is None else list(beat_times), dtype=np.float64)
    if peaks is not None and bpm and downbeat is not None:
        onset_slots: Dict[int, int] = {}
        sixteenth = 60.0 / float(bpm) / 4.0
        for onset_times in peaks.values():
            for onset in onset_times:
                slot = int(np.round((float(onset) - float(downbeat)) / sixteenth))
                if slot >= 0:
                    onset_slots[slot] = onset_slots.get(slot, 0) + 1

        if onset_slots:
            ten_eighth_slots = Chart.slots_per_bar((10, 8))
            pattern_strength = sum(
                onset_slots.get(slot, 0)
                for slot in set(range(0, max(onset_slots) + 1, 20))
            )
            offset_strength = sum(
                onset_slots.get(slot, 0)
                for slot in range(0, max(onset_slots) + 1)
                if slot % ten_eighth_slots in (6, 12, 16)
            )
            repeated_bars = sum(
                1 for slot in range(0, max(onset_slots) + 1, ten_eighth_slots)
                if slot in onset_slots
            )
            if repeated_bars >= 2 and pattern_strength > 0 and offset_strength >= pattern_strength:
                return (10, 8)

        if times.size >= 6:
            return (4, 4)

    if times.size >= 6:
        count = times.size
        if count % 3 == 0 and count % 4 != 0:
            return (3, 4)
    return (4, 4)


def infer_time_signature_changes(
    beat_times: Optional[Sequence[float]] = None,
    peaks: Optional[Mapping[str, Sequence[float]]] = None,
    bpm: Optional[float] = None,
    downbeat: Optional[float] = None,
    starting_signature: Tuple[int, int] = (4, 4),
) -> Dict[int, Tuple[int, int]]:
    """Return bar-start slot to meter changes for clearly repeated boundaries."""
    if not peaks or not bpm or downbeat is None:
        return {}

    # Detect complete two-bar sections. Each candidate meter must have repeated
    # onset accents before a change is emitted.
    onset_slots: List[int] = []
    sixteenth = 60.0 / float(bpm) / 4.0
    for onset_times in peaks.values():
        for onset in onset_times:
            onset_slots.append(int(np.round((float(onset) - float(downbeat)) / sixteenth)))
    if not onset_slots:
        return {}

    changes: Dict[int, Tuple[int, int]] = {}
    max_slot = max(onset_slots)
    ten_slots = Chart.slots_per_bar((10, 8))
    four_slots = Chart.slots_per_bar((4, 4))
    window_slots = ten_slots * 2
    current = starting_signature
    for section_start in range(window_slots, max_slot + 1, window_slots):
        section_end = section_start + window_slots
        section_onsets = [slot for slot in onset_slots if section_start <= slot < section_end]
        if len(section_onsets) < 4:
            continue

        ten_accent_hits = sum(
            1 for slot in section_onsets
            if slot % ten_slots in (0, 6, 12, 16)
        )
        four_boundary_hits = sum(
            1 for slot in section_onsets
            if slot % four_slots == 0
        )

        if four_boundary_hits >= ten_accent_hits and four_boundary_hits >= 4:
            candidate = (4, 4)
        elif ten_accent_hits >= 6:
            candidate = (10, 8)
        else:
            candidate = current

        if candidate != current:
            changes[section_start] = candidate
            current = candidate
    return changes

"""Standard drum-set notation and General MIDI export."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import pretty_midi

from app.grid import BEATS_PER_BAR, CLASSES, SLOTS_PER_BAR, Chart

# Explicit unpitched positions on the percussion staff:
# kick F4, tom A4, snare C5, hi-hat F5, cymbal G5.
PITCHES: Dict[str, Tuple[str, str]] = {
    "kick": ("F4", "normal"),
    "tom": ("A4", "normal"),
    "snare": ("C5", "normal"),
    "hihat": ("F5", "x"),
    "cymbal": ("G5", "x"),
}

PERCUSSION_POSITIONS: Dict[str, Tuple[str, int]] = {
    "kick": ("F", 4),
    "tom": ("A", 4),
    "snare": ("C", 5),
    "hihat": ("F", 5),
    "cymbal": ("G", 5),
}

GM_PITCH: Dict[str, int] = {
    "kick": 36,
    "snare": 38,
    "hihat": 42,
    "tom": 47,
    "cymbal": 49,
}
HANDS: Sequence[str] = ("tom", "snare", "cymbal", "hihat")


def _append_run(voice, classes: Sequence[str], slots: List[List[str]], stem: str) -> None:
    from music21 import note

    index = 0
    count = len(slots)
    while index < count:
        here = [name for name in classes if name in slots[index]]
        if not here:
            end = index + 1
            while end < count and not any(name in slots[end] for name in classes):
                end += 1
            voice.insert(index * 0.25, note.Rest(quarterLength=0.25 * (end - index)))
            index = end
            continue

        for name in classes:
            if name not in slots[index]:
                continue
            display_step, display_octave = PERCUSSION_POSITIONS[name]
            _, head = PITCHES[name]
            drum = note.Unpitched()
            drum.displayStep = display_step
            drum.displayOctave = display_octave
            drum.quarterLength = 0.25
            drum.notehead = head
            drum.stemDirection = stem
            voice.insert(index * 0.25, drum)
        index += 1


def chart_to_score(chart: Chart, title: str = "Drums"):
    """Two-voice percussion part: kick stems down, hands stem up."""
    from music21 import clef, metadata, meter, stream, tempo

    score = stream.Score()
    score.metadata = metadata.Metadata()
    score.metadata.title = title

    part = stream.Part()
    part.partName = "Drums"
    part.insert(0, clef.PercussionClef())
    part.insert(0, meter.TimeSignature("4/4"))
    part.insert(0, tempo.MetronomeMark(number=round(chart.bpm, 2)))

    measure_number = 1
    slot = chart.start_slot
    while slot < chart.end_slot:
        measure = stream.Measure(number=measure_number)
        window = [list(chart.slots.get(slot + offset, [])) for offset in range(SLOTS_PER_BAR)]
        kick = stream.Voice()
        hands = stream.Voice()
        kick.id = "1"
        hands.id = "2"
        _append_run(kick, ("kick",), window, "down")
        _append_run(hands, HANDS, window, "up")
        measure.insert(0, kick)
        measure.insert(0, hands)
        part.append(measure)
        measure_number += 1
        slot += SLOTS_PER_BAR

    score.append(part)
    return score


def write_musicxml(chart: Chart, path: str, title: str = "Drums") -> None:
    score = chart_to_score(chart, title=title)
    score.write("musicxml", fp=path)

    # MusicXML rests may otherwise be placed by the renderer outside the percussion
    # staff. Keep rests on the middle of the staff in both whole-measure and partial
    # runs.
    import re

    output = Path(path)
    xml = output.read_text(encoding="utf-8")
    rest = "<rest><display-step>C</display-step><display-octave>5</display-octave></rest>"
    xml = re.sub(r"<rest\s*/>", rest, xml)
    xml = re.sub(r'<rest\s+measure="yes"\s*/>', rest.replace("<rest>", '<rest measure="yes">'), xml)
    output.write_text(xml, encoding="utf-8")


def write_midi(chart: Chart, path: str) -> None:
    midi = pretty_midi.PrettyMIDI(initial_tempo=float(chart.bpm))
    midi.time_signature_changes.append(pretty_midi.TimeSignature(BEATS_PER_BAR, 4, 0.0))
    drums = pretty_midi.Instrument(program=0, is_drum=True, name="Drums")
    length = min(0.05, chart.sixteenth * 0.8)
    for slot, names in sorted(chart.slots.items()):
        start = max(0.0, chart.slot_time(slot))
        for name in names:
            if name not in GM_PITCH:
                continue
            drums.notes.append(
                pretty_midi.Note(
                    velocity=100,
                    pitch=GM_PITCH[name],
                    start=start,
                    end=start + length,
                )
            )
    midi.instruments.append(drums)
    midi.write(path)


def hit_counts(chart: Chart) -> Dict[str, int]:
    counts = {name: 0 for name in CLASSES}
    for names in chart.slots.values():
        for name in names:
            counts[name] = counts.get(name, 0) + 1
    return counts

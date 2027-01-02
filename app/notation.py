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

    for index in range(len(slots)):
        here = [name for name in classes if name in slots[index]]
        if not here:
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


def chart_to_score(chart: Chart, title: str = "Drums"):
    """Two-voice percussion part: kick stems down, hands stem up."""
    from music21 import clef, metadata, meter, stream, tempo

    score = stream.Score()
    score.metadata = metadata.Metadata()
    score.metadata.title = title

    part = stream.Part()
    part.partName = "Drums"
    part.insert(0, clef.PercussionClef())
    starting_numerator, starting_denominator = chart.time_signature
    part.insert(0, meter.TimeSignature("{}/{}".format(starting_numerator, starting_denominator)))
    part.insert(0, tempo.MetronomeMark(number=round(chart.bpm, 2)))

    measure_number = 1
    slot = chart.start_slot
    current_signature = chart.time_signature
    while slot < chart.end_slot:
        signature = chart.time_signature_changes.get(slot, current_signature)
        bar_slots = Chart.slots_per_bar(signature)
        measure = stream.Measure(number=measure_number)
        if measure_number == 1 or signature != current_signature:
            measure.insert(0, meter.TimeSignature("{}/{}".format(signature[0], signature[1])))
        window = [list(chart.slots.get(slot + offset, [])) for offset in range(bar_slots)]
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
        slot += bar_slots
        current_signature = signature

    score.append(part)
    return score


def write_musicxml(chart: Chart, path: str, title: str = "Drums") -> None:
    score = chart_to_score(chart, title=title)
    score.write("musicxml", fp=path)

    # Percussion onset notes have no notated duration.  Convert engraved rests
    # to forward movements so gaps do not appear on the staff, and remove rhythm
    # symbols (types, dots, beams, and tuplets) from the actual onset notes.
    import xml.etree.ElementTree as ET

    output = Path(path)
    tree = ET.parse(output)
    root = tree.getroot()
    for parent in root.iter():
        for child in list(parent):
            if child.tag.endswith("rest"):
                continue
            if child.tag.endswith("type") or child.tag.endswith("dot") or child.tag.endswith("beam"):
                parent.remove(child)
            if child.tag.endswith("time-modification"):
                parent.remove(child)

    for parent in list(root.iter()):
        for note in list(parent):
            if not note.tag.endswith("note"):
                continue
            rest = next((element for element in note if element.tag.endswith("rest")), None)
            if rest is None:
                continue
            forward = ET.Element("forward")
            duration = next((element for element in note if element.tag.endswith("duration")), None)
            if duration is not None:
                forward.append(ET.Element("duration", duration.attrib))
                forward[-1].text = duration.text
            voice = next((element for element in note if element.tag.endswith("voice")), None)
            if voice is not None:
                forward.append(ET.Element("voice", voice.attrib))
                forward[-1].text = voice.text
            parent.remove(note)
            parent.append(forward)

    ET.register_namespace("", "")
    tree.write(output, encoding="utf-8", xml_declaration=True)


def write_midi(chart: Chart, path: str) -> None:
    midi = pretty_midi.PrettyMIDI(initial_tempo=float(chart.bpm))
    starting_numerator, starting_denominator = chart.time_signature
    midi.time_signature_changes.append(
        pretty_midi.TimeSignature(starting_numerator, starting_denominator, 0.0)
    )
    for slot, (numerator, denominator) in sorted(chart.time_signature_changes.items()):
        midi.time_signature_changes.append(
            pretty_midi.TimeSignature(numerator, denominator, chart.slot_time(slot))
        )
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

from app.grid import quantize_hits
from app.notation import PITCHES, PERCUSSION_POSITIONS, chart_to_score, write_midi, write_musicxml


def test_voice_split_and_pitches():
    peaks = {"kick": [0.0], "snare": [0.0], "tom": [0.25], "hihat": [0.5], "cymbal": [0.75]}
    chart = quantize_hits(peaks, bpm=120.0, downbeat=0.0, duration=2.0)
    score = chart_to_score(chart)
    voices = list(score.recurse().getElementsByClass("Voice"))
    assert len(voices) >= 2

    kick_voice = [voice for voice in voices if voice.id == "1"]
    hand_voice = [voice for voice in voices if voice.id == "2"]
    assert kick_voice
    assert hand_voice
    assert PERCUSSION_POSITIONS["kick"] == ("F", 4)
    assert PERCUSSION_POSITIONS["snare"] == ("C", 5)
    assert PERCUSSION_POSITIONS["tom"] == ("A", 4)
    assert PERCUSSION_POSITIONS["hihat"] == ("F", 5)
    assert PERCUSSION_POSITIONS["cymbal"] == ("G", 5)
    assert PITCHES["kick"][0] == "F4"
    assert PITCHES["hihat"][1] == "x"
    assert PERCUSSION_POSITIONS["hihat"][1] <= 5
    assert PERCUSSION_POSITIONS["cymbal"][1] <= 5


def test_musicxml_and_midi_exports(tmp_path):
    chart = quantize_hits({
        "kick": [0.0], "snare": [0.5], "tom": [], "hihat": [0.25], "cymbal": []
    }, bpm=120.0, downbeat=0.0, duration=2.0)
    xml = tmp_path / "score.musicxml"
    midi = tmp_path / "drums.mid"
    write_musicxml(chart, str(xml))
    write_midi(chart, str(midi))
    assert xml.exists() and xml.stat().st_size > 100
    xml_text = xml.read_text(encoding="utf-8")
    assert "<unpitched>" in xml_text
    assert "<display-step>F</display-step>" in xml_text
    assert "<pitch>" not in xml_text
    assert "<display-step>C</display-step>" in xml_text
    assert "<rest" not in xml_text
    assert "<type>" not in xml_text
    assert "<dot" not in xml_text
    assert "<beam>" not in xml_text
    assert midi.exists() and midi.stat().st_size > 0

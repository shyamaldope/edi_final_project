"""J6: the user study summary script, on a SYNTHETIC record sheet (no real participant)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "user_study_report", ROOT / "scripts" / "user_study_report.py"
)
assert spec and spec.loader
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def _row(**over: str) -> dict[str, str]:
    row = {
        "participant": "P01", "language": "mr", "persona": "A", "t1_seconds": "300",
        "t1_questions": "12", "t1_used_voice": "no", "t2_next_step_correct": "yes",
        "t3_seconds": "600", "t3_finished": "yes", "helped": "0", "voice_language": "mr",
        "voice_worked": "yes", "voice_chips_right": "4/5", "trust1": "4", "trust2": "3",
        "trust3": "5", "problems": "could not find the PDF button", "wording": "",
    }  # fmt: skip
    row.update({f"sus{i}": "3" for i in range(1, 11)})
    row.update(over)
    return row


def test_sus_is_scored_the_standard_way() -> None:
    best = _row(**{f"sus{i}": ("5" if i % 2 else "1") for i in range(1, 11)})
    worst = _row(**{f"sus{i}": ("1" if i % 2 else "5") for i in range(1, 11)})
    assert report.sus_score(best) == 100.0
    assert report.sus_score(worst) == 0.0
    assert report.sus_score(_row()) == 50.0  # all neutral
    assert report.sus_score(_row(sus4="")) is None  # incomplete: not scored


def test_summary_counts_and_reports_failures() -> None:
    rows = [
        _row(),
        _row(
            participant="P02",
            language="hi",
            t1_seconds="900",
            t2_next_step_correct="no",
            t3_finished="no",
            t3_seconds="",
            helped="2",
            voice_language="hi",
            voice_worked="no",
            wording="results: 'pre-check' -> did not understand",
        ),  # fmt: skip
    ]
    s = report.summarise(rows)
    assert s["participants"] == 2 and s["next_step"] == 1 and s["t3_finished"] == 1
    assert s["t1"] == [300.0, 900.0] and s["t3"] == [600.0] and s["helped"] == 2
    assert s["voice"] == {"mr": [True], "hi": [False]}
    md = report.to_markdown(s)
    assert "Could say the next step (task 2) | 1/2" in md
    assert "Voice worked, hi | 0/1" in md
    assert "P02 (hi): results: 'pre-check' -> did not understand" in md
    assert "P01: could not find the PDF button" in md
    assert "Pre-check only. Final verification by the government authority." in md


def test_the_blank_record_sheet_has_every_column_the_script_reads() -> None:
    header = (ROOT / "docs" / "user_study" / "record_sheet.csv").read_text("utf-8").split("\n")[0]
    assert set(header.split(",")) == set(_row())

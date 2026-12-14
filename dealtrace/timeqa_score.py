"""Scoring-only entry point for TimeQA's test release without span annotations.

Run the archived V4 code with an explicit adapter at the evaluation boundary.
Neither rank.offsets (training) nor the question reader is changed.
"""

import hashlib
import json
import re
from pathlib import Path

from .v4 import metrics, run

DIAGNOSTIC = "literal_answer_presence"
annotated_offsets = metrics.offsets
original_report = metrics.report
original_save = metrics.save


def occurrences(row):
    if "from" in row or "end" in row:
        return annotated_offsets(row)
    # Literal, case-sensitive matches, including repeats. Never count an
    # empty target. No match is a miss, even for an otherwise valid answer.
    found = []
    for answer in row["targets"]:
        if not answer:
            continue
        for m in re.finditer("(?=" + re.escape(answer) + ")", row["context"]):
            found.append((m.start(), m.start() + len(answer)))
    if any(row["targets"]) and not found:
        raise ValueError("Unaligned reference. Do not drop answerable questions.")
    return found


def bind(folder):
    """Pin this additional layer independently of the original experiment."""
    path = folder / "scoring-adapter.json"
    stamp = {
        "diagnostic": DIAGNOSTIC,
        "files": {
            name: hashlib.sha256(Path(name).read_bytes()).hexdigest()
            for name in ("dealtrace/timeqa_score.py", "scripts/v4-eval.sh")
        },
    }
    if path.exists():
        if json.loads(path.read_text())["stamp"] != stamp:
            raise ValueError("TimeQA scoring adapter changed")
    else:
        metrics.save(
            path,
            {
                "stamp": stamp,
                "archive": Path.cwd().name + ".tar.gz"
                if Path("sources.json").is_file()
                else None,
            },
        )


def label_report(folder, summary):
    original_report(folder, summary)
    path = folder.parent / "v4-report.md"
    text = (
        path.read_text()
        .replace(
            "Coverage counts any complete annotated answer at the original offsets among answerable questions. A matching string elsewhere does not count.",
            "The test release omits reference offsets. Test retrieval is an exploratory answer-text check adopted after retrieval. It counts any complete, case-sensitive reference string inside a selected excerpt on an answerable question. Another occurrence can count even when it describes the wrong event. Official exact match and token F1 are unchanged.",
        )
        .replace("Gold-offset coverage", "Test answer-text presence")
        .replace(
            "Abstention accuracy | Coverage |", "Abstention accuracy | Text present |"
        )
        .replace(
            "Validation reports evidence retrieval only.",
            "Validation coverage uses the annotated offsets. It is not directly comparable with test answer-text presence.",
        )
    )
    extra = json.loads((folder / "scoring-adapter.json").read_text())
    text += f"\nScoring adapter and reproduction archive `{extra['archive']}`. Use this archive for the test release without offsets.\n"
    note = folder / "recovery.md"
    if note.exists():
        text += "\n" + note.read_text()
    tmp = path.with_suffix(".part")
    tmp.write_text(text)
    tmp.replace(path)


def save_summary(path, data):
    if path.name in ("retrieval.json", "summary.json") and data.get("split") == "test":
        data["coverage_kind"] = DIAGNOSTIC
    original_save(path, data)


def main():
    # Only the scorer's view of evidence changes. The original frozen module
    # still verifies the input hashes, model, prompts and full configuration.
    folder = run.ROOT / "v4-test"
    run.prepare("test")
    bind(folder)
    metrics.offsets = occurrences
    metrics.report = label_report
    metrics.save = save_summary
    run.main()


if __name__ == "__main__":
    main()

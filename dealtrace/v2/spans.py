"""Contract-local, verbatim span candidates. All offsets index the original text."""

import re
from dataclasses import dataclass

MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
DAY = r"\d{1,2}(?:st|nd|rd|th)?"
DATE = re.compile(
    rf"\b(?:{MONTH}\s+{DAY}|{DAY}\s+(?:day of\s+)?{MONTH})[,]?\s+(?:19|20)\d\d\b|\b\d{{1,2}}[/-]\d{{1,2}}[/-](?:19|20)?\d\d\b",
    re.IGNORECASE,
)
JURISDICTION = re.compile(
    r"(?i)laws? of (?:the )?(?:(?:state|province|commonwealth) of )?([a-z][a-z .-]{1,42}?)(?=[,;.\n)]|\s+(?:without|applicable|excluding|and|as|irrespective|regardless|govern|except|shall|in|with|other than)\b|$)"
)
TITLE = re.compile(
    r"(?im)^[ \t]*([^\n]{0,85}\b(?:agreement|contract|lease|amendment|addendum|indenture|memorandum of understanding)\b)[ \t]*$"
)
ALIAS = re.compile(r'\(\s*(?:the\s+)?["“]([^"”\n]{2,48})["”]\s*\)')
SPLIT = re.compile(
    r'\n\s*\n|(?<=[;!?])\s+|(?<=\.)\s+(?=[A-Z("“])|\s+(?=\([a-z0-9]{1,3}\)\s+)'
)
ABBR = re.compile(r"(?:\b(?:inc|ltd|co|corp|no|sec|mr|dr)|\b[A-Z])\.$", re.IGNORECASE)
META = ("Parties", "Document Name", "Agreement Date")
DATES = ("Agreement Date", "Effective Date", "Expiration Date")


@dataclass(frozen=True)
class Piece:
    start: int
    text: str


def pieces(p):
    """Retain sentence and subclause boundaries, avoiding abbreviation breaks."""
    items = []
    last = 0
    for m in SPLIT.finditer(p.text):
        if m.start() - last < 20 or ABBR.search(
            p.text[max(0, m.start() - 10) : m.start()]
        ):
            continue
        raw = p.text[last : m.start()]
        if raw.strip():
            items.append(
                Piece(p.start + last + len(raw) - len(raw.lstrip()), raw.strip())
            )
        last = m.end()
    raw = p.text[last:]
    if raw.strip():
        items.append(Piece(p.start + last + len(raw) - len(raw.lstrip()), raw.strip()))
    return items


def special(p, cat):
    if cat in DATES:
        pattern = DATE
    elif cat == "Governing Law":
        pattern = JURISDICTION
    elif cat == "Document Name":
        pattern = TITLE
    elif cat == "Parties":
        pattern = ALIAS
    else:
        return []
    items = []
    for m in pattern.finditer(p.text):
        idx = 1 if m.lastindex else 0
        raw = m[idx]
        items.append(
            Piece(p.start + m.start(idx) + len(raw) - len(raw.lstrip()), raw.strip())
        )
    return items


def select(p, cat, parts, values):
    """One best snippet per returned passage, with multiple sourced alternatives."""
    targets = special(p, cat)
    if cat == "Parties":
        # CUAD parties include aliases and names. Keep the party recital intact.
        return [Piece(p.start + len(p.text) - len(p.text.lstrip()), p.text.strip())]
    if targets and cat in ("Document Name", "Agreement Date", "Governing Law"):
        return targets[:2]
    order = sorted(range(len(parts)), key=lambda i: -values[i])
    best = order[0]
    result = [parts[best]]
    if targets and cat in DATES:
        inside = [
            x
            for x in targets
            if parts[best].start <= x.start < parts[best].start + len(parts[best].text)
        ]
        if inside:
            result = inside[:1] + result
    if len(order) > 1 and values[order[1]] > max(-2.0, values[best] - 2.5):
        result.append(parts[order[1]])
    return result

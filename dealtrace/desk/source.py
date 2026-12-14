"""Offline document import. All selection offsets count Unicode code points."""

import hashlib
import re
from array import array
from datetime import datetime
from html import unescape
from html.parser import HTMLParser

NORMALIZER = "visible-text-v1"
MAX_BYTES = 5 * 1024 * 1024
BLOCK = {
    "p",
    "div",
    "tr",
    "td",
    "th",
    "br",
    "hr",
    "li",
    "section",
    "article",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "table",
    "pre",
    "blockquote",
}
HIDDEN = {
    "script",
    "style",
    "head",
    "template",
    "noscript",
    "svg",
    "ix:hidden",
    "ix:header",
    "iframe",
    "object",
}


def sha(data):
    return hashlib.sha256(
        data if isinstance(data, bytes) else data.encode()
    ).hexdigest()


class Visible(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=False)
        self.raw = raw
        self.lines = [0] + [m.end() for m in re.finditer("\n", raw)]
        self.skip = []
        self.parts = []
        self.starts = array("I")
        self.ends = array("I")
        self.space = ""

    def pos(self):
        line, col = self.getpos()
        return self.lines[line - 1] + col

    def handle_starttag(self, tag, attrs):
        hidden = dict(attrs).get("style") or ""
        if (
            tag in HIDDEN
            or (
                tag not in {"br", "hr", "img", "input", "meta", "link", "source", "wbr"}
                and (
                    "hidden" in dict(attrs)
                    or re.search(
                        r"(display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?:px|em|pt|rem)?\s*(?:;|$))",
                        hidden,
                        re.IGNORECASE,
                    )
                )
            )
            or self.skip
            and tag == self.skip[-1]
        ):
            self.skip.append(tag)
        if tag in BLOCK and not self.skip:
            self.space = "\n"

    def handle_endtag(self, tag):
        if self.skip and tag == self.skip[-1]:
            self.skip.pop()
        if tag in BLOCK and not self.skip:
            self.space = "\n"

    def emit(self, s, offset, entity_end=None):
        if self.skip:
            return
        for token in re.finditer(r"\S+|\s+", s):
            word = token[0]
            if word.isspace():
                if self.space != "\n":
                    self.space = " "
                continue
            a = offset + token.start()
            b = offset + token.end()
            if self.space and self.parts:
                self.parts.append(self.space)
                self.starts.append(self.ends[-1])
                self.ends.append(a)
            self.space = ""
            self.parts.append(word)
            if entity_end:
                self.starts.extend([offset] * len(word))
                self.ends.extend([entity_end] * len(word))
            else:
                self.starts.extend(range(a, b))
                self.ends.extend(range(a + 1, b + 1))

    def handle_data(self, s):
        self.emit(s, self.pos())

    def handle_entityref(self, name):
        a = self.pos()
        end = a + 1 + len(name)
        end += int(self.raw[end : end + 1] == ";")
        self.emit(unescape(self.raw[a:end]), a, end)

    def handle_charref(self, name):
        self.handle_entityref("#" + name)


class Document:
    def __init__(self, raw, name):
        if not raw or len(raw) > MAX_BYTES:
            raise ValueError("Choose a nonempty source up to 5 MiB.")
        if not name.lower().endswith((".txt", ".html", ".htm")):
            raise ValueError("Use a UTF-8 .txt, .htm or .html document.")
        try:
            self.raw = raw.decode("utf-8")
        except UnicodeError:
            raise ValueError("Save the source as UTF-8 first.") from None
        if re.search(r"[\x00-\x08\x0b\x0e-\x1f\x7f]", self.raw):
            raise ValueError("Binary documents are unsupported.")
        self.id = sha(raw)
        self.offset = int(self.raw.startswith("\ufeff"))
        self.map = None
        self.text = self.raw[self.offset :]
        if not name.lower().endswith(".txt"):
            self.map = Visible(self.text)
            try:
                self.map.feed(self.text)
                self.map.close()
            except (ValueError, AssertionError, IndexError):
                raise ValueError("The HTML could not be normalized.") from None
            self.text = "".join(self.map.parts)
        elif "\r" in self.text:
            self.map = Visible("")
            for m in re.finditer(r"\r\n?|[^\r]+", self.text):
                if m[0].startswith("\r"):
                    self.map.starts.append(m.start())
                    self.map.ends.append(m.end())
                else:
                    self.map.starts.extend(range(m.start(), m.end()))
                    self.map.ends.extend(range(m.start() + 1, m.end() + 1))
            self.text = self.text.replace("\r\n", "\n").replace("\r", "\n")
        if (
            not self.text.strip()
            or "Your Request Originates from an Undeclared Automated Tool" in self.text
        ):
            raise ValueError("No readable filing was found.")
        self.hash = sha(self.text)

    def cite(self, a, b):
        if not 0 <= a < b <= len(self.text) or b - a > 6000:
            raise ValueError("Select up to 6,000 characters from the document.")
        i, j = (self.map.starts[a], self.map.ends[b - 1]) if self.map else (a, b)
        return {
            "start": a,
            "end": b,
            "quote": self.text[a:b],
            "raw_start": len(self.raw[: i + self.offset].encode()),
            "raw_end": len(self.raw[: j + self.offset].encode()),
        }


MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\.?"
DATE = re.compile(
    rf"\b(?:\d{{4}}-\d{{2}}-\d{{2}}|{MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:day of )?{MONTH},?\s+\d{{4}})\b",
    re.IGNORECASE,
)
NONOPERATIVE = re.compile(
    r"\b(?:not|never|prohibited|no assignment|shall|will|may(?!\s+\d)|would|intends? to|agrees? to|desires? to|subject to (?:the )?(?:prior |written )?(?:consent|approval|closing)|upon (?:the )?closing|if|unless|proposed|contingent|provided that|doesn.t)\b",
    re.IGNORECASE,
)
ASSIGN = re.compile(
    r"\b(?:hereby\s+)?(?:assigns?|assigned|transfers?|transferred|conveys?|conveyed)\b",
    re.IGNORECASE,
)
GRANT = re.compile(
    r"\b(?:hereby\s+)?(?:grants?|granted|licenses?|licensed)\b", re.IGNORECASE
)
CONSENT = re.compile(
    r"\b(?:consents?|consented|consenting|authorizes?|approves?|approval|permission)\b",
    re.IGNORECASE,
)
OP = re.compile(
    r"\b(?:hereby\s+(?:grants?,?\s+)?(?:assigns|transfers|conveys)|assigns|transfers|assigned|transferred|conveyed|conveys)\b",
    re.IGNORECASE,
)
PARTIAL = re.compile(
    r"\b(?:part of|portion|partial|percent|limited to|only the|solely|some of|fraction|retains?)\b|%",
    re.IGNORECASE,
)
ALIAS = {
    "assignor",
    "assignee",
    "licensor",
    "licensee",
    "seller",
    "buyer",
    "transferor",
    "transferee",
    "company",
    "party",
    "it",
    "the company",
}


def dates(text):
    for m in DATE.finditer(text):
        v = re.sub(
            r"(?<=\d)(st|nd|rd|th)\b|day of |[,.]", "", m[0], flags=re.IGNORECASE
        )
        for fmt in ("%Y-%m-%d", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y"):
            try:
                when = datetime.strptime(v, fmt).date()
            except ValueError:
                continue
            yield when, m.start(), m.end()
            break


def canon(name):
    return " ".join(re.sub("[.,]", "", name.casefold()).split())


def status(quote):
    if re.search(
        r"\b(?:whereas|recitals?|recites|previously assigned)\b", quote, re.IGNORECASE
    ):
        return "recital"
    if (
        CONSENT.search(quote)
        and re.search(
            r"\b(?:consents|authorizes|approves|consented)\b", quote, re.IGNORECASE
        )
        and not NONOPERATIVE.search(quote)
    ):
        return "consent"
    if CONSENT.search(quote) and re.search(
        r"\b(?:requires?|required|without|unless|prior|subject to)\b",
        quote,
        re.IGNORECASE,
    ):
        return "restriction"
    if NONOPERATIVE.search(quote):
        return "conditional"
    if OP.search(quote):
        return "partial" if PARTIAL.search(quote) else "assignment"
    if re.search(r"\b(?:grants|granted|licenses|licensed)\b", quote, re.IGNORECASE):
        return "grant"
    return "conditional"


def parties(text):
    result = {}
    for m in re.finditer(
        r'\(\s*(?:the\s+)?["“]?(Assignor|Assignee|Licensee|Licensor|Transferor|Transferee)["”]?\s*\)',
        text,
        re.IGNORECASE,
    ):
        part = re.split(
            r"\b(?:among|between|and|by)\s+|[;)\n]",
            text[max(m.start() - 450, 0) : m.start()],
        )[-1]
        part = re.split(r",\s+(?:a|an|the)\s+", part)[0].strip(' ,“”"')
        if 2 <= len(part) <= 120 and canon(part) not in ALIAS:
            result.setdefault(m[1].lower(), set()).add(part.rstrip(","))
    return {k: next(iter(v)) for k, v in result.items() if len(v) == 1}


def expand_alias(text, name):
    if not name or len(name) < 3 or canon(name) in ALIAS:
        return name
    found = set()
    for m in re.finditer(
        r"(?<!\w)"
        + re.escape(name)
        + r"(?: [A-Z][\w-]+){0,4}(?:,? (?:Inc\.?|LLC|Ltd\.?|University|Corporation|Corp\.?))(?!\w)",
        text,
    ):
        rest = text[m.end() : m.end() + 420].split(")", 1)[0]
        if re.search(r'["“]' + re.escape(name) + r'["”]', rest, re.IGNORECASE):
            found.add(m[0])
    return next(iter(found)) if len(found) == 1 else name


def pair_names(s, aliases):
    verb = re.search(
        r"\b(?:hereby\s+)?(?:assigns|transfers|assigned|transferred|conveys|conveyed|grants|granted|licenses)\b",
        s,
        re.IGNORECASE,
    )
    if not verb:
        return "", ""
    who = re.sub(r"^(?:§\s*)?\d+(?:\.\d+)*\.?\s+", "", s[: verb.start()].strip())
    who = re.split(r",\s+(?!(?:Inc\.?|Ltd\.?|LLC|Corp\.?)$)|;\s*|:\s*", who)[-1].strip()
    to = re.search(
        r"\bto\s+([^;:]+?)(?=\s+(?:an? |the |all |effective|as of|on |under |from |in |for |its |this )|[.;]?$)",
        s[verb.end() :],
        re.IGNORECASE,
    )
    whom = to[1].strip(" ,.") if to else ""
    return tuple(aliases.get(canon(v).removeprefix("the "), v) for v in (who, whom))


def suggest(text):
    aliases = parties(text[:20000])
    choices = list(dates(text[:30000]))[:120]
    primary = next(
        (
            d
            for d, i, j in choices
            if re.search(
                r"effective(?: as of| on| from)?(?: the)?\s*$",
                text[max(0, i - 30) : i],
                re.IGNORECASE,
            )
        ),
        None,
    )
    items = []
    for line in re.finditer(r"[^\n\r]+", text):
        for m in re.finditer(r".+?(?:[.!?](?=\s+(?:[A-Z0-9]|$))|$)", line[0]):
            s = m[0].strip()
            if not (
                OP.search(s)
                or CONSENT.search(s)
                or re.search(
                    r"\b(?:grants|granted|hereby licenses|shall not assign)\b",
                    s,
                    re.IGNORECASE,
                )
            ):
                continue
            if len(s) > 6000:
                continue
            a = line.start() + m.start() + len(m[0]) - len(m[0].lstrip())
            role = status(s)
            own = next(dates(s), None)
            when = own[0] if own else primary
            x, y = pair_names(s, aliases)
            if role == "grant":
                x = expand_alias(text[:20000], x)
                y = expand_alias(text[:20000], y)
            section = re.match(r"(?:§\s*)?(\d+(?:\.\d+)*)", s)
            items.append(
                {
                    "start": a,
                    "end": a + len(s),
                    "role": role,
                    "sender": x,
                    "recipient": y,
                    "effective": when.isoformat() if when else "",
                    "section": section[1] if section else "",
                }
            )
            if len(items) >= 60:
                return items
    return items


def anchors(doc, claim):
    cite = doc.cite(claim.start, claim.end)
    q = cite["quote"]
    if len(q.strip()) < 12:
        raise ValueError(
            "Select the operative sentence or a complete supporting excerpt."
        )
    if claim.role == "restriction" and not CONSENT.search(q):
        raise ValueError("Choose the assignment restriction or consent clause.")
    if claim.role in ("grant", "assignment", "consent"):
        if status(q) != claim.role:
            raise ValueError(
                "This passage does not establish the chosen action. Check its wording or flag it for review."
            )
        a = claim.start
        left = max(doc.text.rfind(ch, 0, a) for ch in ".!?\n;")
        if re.search(
            r"\b(?:not|unless|if|conditional|subject to|whereas|upon closing)\b",
            doc.text[left + 1 : a],
            re.IGNORECASE,
        ):
            raise ValueError(
                "Include the preceding qualification and flag it for review."
            )
        suffix = (
            re.split(r"[.!?\n;]", doc.text[claim.end : claim.end + 6000], 1)[0]
            if not q.rstrip().endswith((".", "?", "!"))
            else ""
        )
        if (
            NONOPERATIVE.search(suffix)
            or PARTIAL.search(suffix)
            or re.search(
                r"\b(?:subject to|except|contingent|until|upon)\b",
                suffix,
                re.IGNORECASE,
            )
        ):
            raise ValueError(
                "The selection omits a condition. Include it and flag for review."
            )
        if (
            claim.end < len(doc.text)
            and doc.text[claim.end].isalnum()
            and q[-1].isalnum()
        ):
            raise ValueError("Select complete words.")
    evidence = [cite]
    if claim.executed:
        d = next(((a, b) for v, a, b in dates(doc.text) if v == claim.executed), None)
        if not d:
            raise ValueError("The execution date must appear in the document.")
        evidence.append(doc.cite(*d))
    if claim.role == "grant":
        section = re.match(
            r"(?:§\s*|section\s+)?(\d+(?:\.\d+)*)(?![\d.]+\d)", q.strip(), re.IGNORECASE
        )
        if not section or section[1] != claim.section:
            raise ValueError(
                "Select the numbered grant including its section heading and match the section number."
            )
    if claim.role in ("grant", "assignment"):
        expected = pair_names(q, parties(doc.text[:20000]))
        for field, actual, expected_name in zip(
            ("sender", "recipient"),
            (claim.sender, claim.recipient),
            expected,
            strict=True,
        ):
            if not expected_name or canon(actual) != canon(
                expand_alias(doc.text[:20000], expected_name)
            ):
                raise ValueError(
                    f"Could not substantiate the {field} in this direction. Check the complete clause and defined parties or flag it for review."
                )
    if claim.role in ("grant", "assignment"):
        if any(
            canon(v).removeprefix("the ") in ALIAS or not canon(v)
            for v in (claim.sender, claim.recipient)
        ) or canon(claim.sender) == canon(claim.recipient):
            raise ValueError("Resolve both parties to different names in this source.")
        for value in (claim.sender, claim.recipient):
            pattern = r"(?<!\w)" + re.escape(value) + r"(?!\w)"
            match = re.search(pattern, q, re.IGNORECASE)
            if match:
                continue
            match = re.search(pattern, doc.text, re.IGNORECASE)
            if not match:
                raise ValueError("Both party names must appear in this document.")
            evidence.append(doc.cite(match.start(), match.end()))
    if claim.role in ("grant", "assignment", "consent", "partial", "recital"):
        if not claim.effective:
            raise ValueError("Supply the date stated in the source.")
        local = list(dates(q))
        explicit = {
            v
            for v, a, b in local
            if re.search(
                r"effective(?: as of| on| from)?(?: the)?\s*$",
                q[max(0, a - 35) : a],
                re.IGNORECASE,
            )
        }
        allowed = explicit or {v for v, _, _ in local}
        if not allowed:
            allowed = {
                v
                for v, a, b in dates(doc.text)
                if re.search(
                    r"effective(?: as of| on| from)?(?: the)?\s*$",
                    doc.text[max(0, a - 35) : a],
                    re.IGNORECASE,
                )
            }
        if allowed != {claim.effective}:
            raise ValueError(
                "The effective date must match the clause or a single explicit effective date in the document."
            )
        d = next(((a, b) for v, a, b in dates(doc.text) if v == claim.effective), None)
        if not d:
            raise ValueError("The selected effective date must appear in the source.")
        if not any(v == claim.effective for v, _, _ in dates(q)):
            evidence.append(doc.cite(*d))
    return evidence


def validate_consent(quote, grant, transfer):
    m = re.search(
        r"\b(?:consents|authorizes|approves|consented)\b", quote, re.IGNORECASE
    )
    prefix = (
        re.sub(
            r"\b(?:hereby|expressly|irrevocably)\b",
            "",
            quote[: m.start()],
            flags=re.IGNORECASE,
        )
        if m
        else ""
    )

    def has(text, name):
        return (" " + canon(name) + " ") in (" " + canon(text).strip(" ;:") + " ")

    if (
        not m
        or not canon(prefix).endswith(canon(grant["sender"]))
        or not has(prefix, grant["sender"])
        or not all(
            has(quote[m.end() :], name)
            for name in (transfer["sender"], transfer["recipient"])
        )
    ):
        raise ValueError(
            "Select consent naming the original grantor and both transfer parties. Unresolved aliases remain a document request."
        )
    return grant["sender"]

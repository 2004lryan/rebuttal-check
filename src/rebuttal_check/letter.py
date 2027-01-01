"""Parse a response letter (LaTeX or Markdown) into reviewer comments and responses."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from pathlib import Path

from .latex import (carry, document_body, find_env_end, latex_to_text, read_group, read_optional,
                    skip_group, strip_comments)
from .textnorm import PLACEHOLDER


class LetterError(Exception):
    pass


@dataclass
class Ref:
    """A page, line or section reference written in the letter."""

    kind: str  # "page", "line" or "section"
    start: str
    end: str
    text: str

    def as_range(self) -> tuple[int, int] | None:
        try:
            return int(self.start), int(self.end)
        except ValueError:
            return None

    def to_dict(self) -> dict:
        return {"kind": self.kind, "start": self.start, "end": self.end, "text": self.text}


@dataclass
class Quote:
    """A passage the response says is now in the manuscript ("new") or was taken out ("old")."""

    role: str  # "new" or "old"
    text: str  # plain text, for display
    match_text: str  # plain text with PLACEHOLDER (and its source) for math, citations and references
    how: str  # how it was recognised, e.g. 'label "Revised text:"' or 'phrase "now reads"'
    refs: list[Ref] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"role": self.role, "text": self.text, "how": self.how,
                "refs": [r.to_dict() for r in self.refs]}


@dataclass
class Item:
    """One reviewer comment with the authors' response."""

    reviewer: str | None
    comment_id: str | None
    comment: str
    response: str | None  # None when the comment and the response could not be told apart
    line: int  # line of the letter where the item starts
    quotes: list[Quote] = field(default_factory=list)
    refs: list[Ref] = field(default_factory=list)
    auto_id: bool = False
    #: True when the letter marks responses with labels or environments and this item has none:
    #: the comment is taken to have no response.
    no_response_label: bool = False

    @property
    def label(self) -> str:
        parts = []
        if self.reviewer:
            parts.append(self.reviewer if not self.reviewer.isdigit() and len(self.reviewer) > 1
                         else f"Reviewer {self.reviewer}")
        if self.comment_id:
            parts.append(f"Comment {self.comment_id}")
        return ", ".join(parts) or f"Item at line {self.line}"

    def to_dict(self) -> dict:
        return {"reviewer": self.reviewer, "comment_id": self.comment_id, "label": self.label,
                "letter_line": self.line, "comment": self.comment, "response": self.response,
                "quotes": [q.to_dict() for q in self.quotes],
                "refs": [r.to_dict() for r in self.refs]}


# ---------------------------------------------------------------------------------------------
# References: "page 5, lines 120-125", "p. 5, l. 12", "pp. 5-6", "Section 3.2", "Appendix B"

_RANGE = r"(\d+)(?:\s*(?:--?-?|\u2013|\u2014|to|through)\s*(\d+))?(?:\s+(?:and|&)\s+(\d+)\b)?"
_REF_PATTERNS = [
    ("page", re.compile(r"(?<![\w.])(?:pages?|pp?\.)\s*~?\s*" + _RANGE, re.I)),
    ("line", re.compile(r"(?<![\w.])(?:lines?|ll?\.)\s*~?\s*" + _RANGE, re.I)),
    ("section", re.compile(r"(?<![\w.])(?:sections?|sects?\.|secs?\.|\u00a7)\s*~?\s*(\d+(?:\.\d+)*|(?-i:[A-Z])(?:\.\d+)*)\b(?!\.\d)", re.I)),
    ("section", re.compile(r"(?<![\w.])appendix\s+((?-i:[A-Z])(?:\.\d+)*)\b", re.I)),
]


def parse_refs(text: str) -> list[Ref]:
    refs: list[Ref] = []
    for kind, pat in _REF_PATTERNS:
        for m in pat.finditer(text):
            start = m.group(1)
            end = m.group(2) if kind != "section" and m.lastindex and m.lastindex >= 2 and m.group(2) else start
            if kind != "section":
                a, b = int(start), int(end)
                if b < a or b - a > 200:
                    end = start
            label = re.sub(r"\s+", " ", m.group(0).replace("~", " ").replace("---", "-").replace("--", "-"))
            refs.append(Ref(kind, start, end, label.strip()))
            if kind != "section" and m.lastindex and m.lastindex >= 3 and m.group(3):
                refs.append(Ref(kind, m.group(3), m.group(3), f"{'page' if kind == 'page' else 'line'} {m.group(3)}"))
    seen = set()
    out = []
    for r in refs:
        key = (r.kind, r.start, r.end)
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


# ---------------------------------------------------------------------------------------------
# Line classification

_COMMENT_WORDS = r"(?:comment|point|remark|issue|question|concern|query)"
_COMMENT_LABEL = re.compile(
    r"""^(?:
        (?:reviewer|referee|rev\.?)\s*\#?\s*(?P<rev1>\d+|[A-Z])\s*[,.:;/\u2013\u2014-]?\s*"""
    + _COMMENT_WORDS + r"""\s*\#?\s*(?P<id1>\d+(?:\.\d+)*[a-z]?)
      | """ + _COMMENT_WORDS + r"""\s*\#?\s*(?P<id2>\d+(?:[.\-]\d+)*[a-z]?)
      | R(?:ev)?\s*(?P<rev3>\d+)\s*[.:\-]\s*(?:[CQP]\s*)?(?P<id3>\d+(?:\.\d+)*)
      | R(?P<rev4>\d+)\s*[CQP](?P<id4>\d+)
    )(?P<after>.*)$""", re.I | re.X)
_REVIEWER_HEAD = re.compile(
    r"^(?:(?:responses?|repl(?:y|ies)|answers?|comments?)\s+(?:to|from|of|by)\s+(?:the\s+)?)?"
    r"(?:reviewer|referee)\s*\#?\s*(?P<rev>\d+|[A-Z]|[IVX]+)\b(?P<after>.*)$", re.I)
_EDITOR_HEAD = re.compile(
    r"^(?:(?:responses?|repl(?:y|ies)|answers?|comments?)\s+(?:to|from|of|by)\s+(?:the\s+)?)?"
    r"(?P<kind>(?:associate|academic|handling|managing|guest|section)\s+)?editor(?:['\u2019]s)?"
    r"(?:\s+comments?)?\s*[:.]?\s*$", re.I)
_RESPONSE_LABEL = re.compile(
    r"^(?:(?:the\s+)?authors?['\u2019]?s?\s+|our\s+)?(?:response|reply|answer|rebuttal)"
    r"(?:\s*\#?\s*\d+(?:[.\-]\d+)*[a-z]?)?"
    r"(?:\s+to\s+(?:the\s+)?(?:comment|point|remark|question|issue|reviewer)?\s*[\w.\-]*)?"
    r"\s*(?:[:.\u2013\u2014-]|$)", re.I)
# A response label alone, e.g. inside bold markup with the text after the markup.
_RESPONSE_WORD_ONLY = re.compile(
    r"^(?:(?:the\s+)?authors?['\u2019]?s?\s+|our\s+)?(?:response|reply|answer|rebuttal)"
    r"(?:\s*\#?\s*\d+(?:[.\-]\d+)*[a-z]?)?(?P<after>.*)$", re.I)
_RAW_RESPONSE_WORD = re.compile(r"(?:response|reply|answer|rebuttal)", re.I)
_RAW_TAIL = re.compile(
    r"(?:\s*\#?\s*\d+(?:[.\-]\d+)*[a-z]?)?(?:\s+to\s+(?:the\s+)?(?:comment|point|remark|question|issue|reviewer)?\s*[\w.\-]*)?"
    r"(?:\s*\([^)\n]{0,60}\))?(?:\s|[:.\u2013\u2014\-)\]}]|\*\*|__|\*|_)*")

NEW_LABEL = re.compile(
    r"^(?:(?:revised|new|added|updated|inserted|amended|modified|changed)"
    r"(?:\s+(?:text|sentences?|paragraphs?|passages?|version|wording|caption))?|changed\s+to|now\s+reads)"
    r"\s*(?:\((?P<loc>[^)]*)\))?\s*:", re.I)
OLD_LABEL = re.compile(
    r"^(?:(?:original|old|previous|removed|deleted|former)"
    r"(?:\s+(?:text|sentences?|paragraphs?|passages?|version|wording|caption))?)"
    r"\s*(?:\((?P<loc>[^)]*)\))?\s*:", re.I)
LOCATION_LABEL = re.compile(r"^(?:location|where)\s*:\s*(?P<loc>.+)$", re.I)

COMMENT_ENVS = {"comment", "reviewercomment", "revcomment", "rcomment", "point", "concern",
                "question", "issue"}
REPLY_ENVS = {"reply", "response", "answer", "authorresponse", "rebuttal", "resp"}
NEW_ENVS = {"revised", "revisedtext", "newtext"}
OLD_ENVS = {"original", "originaltext", "oldtext"}
NEW_MACROS = {"revised", "revisedtext", "newtext"}
OLD_MACROS = {"original", "originaltext", "oldtext"}


def _plain_line(line: str, fmt: str) -> str:
    if fmt == "latex":
        return re.sub(r"\s+", " ", latex_to_text(line)).strip()
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", line)
    t = t.replace("**", "").replace("__", "")
    t = re.sub(r"^\s*[*_]+|[*_]+\s*$", "", t)
    return t.strip()


def _bold_label(raw: str, fmt: str, pattern: re.Pattern) -> bool:
    """The line starts with a label set in bold (or similar), such as "**Comment 1.1** Please ..." or
    ``\\textbf{Comment 1.1} Please ...``: the whole bold part is the label."""
    if fmt == "markdown":
        m = re.match(r"^\s*(\*\*|__)(.+?)\1", raw)
        inner = m.group(2) if m else None
    else:
        m = re.match(r"^\s*(?:\\noindent\s*)?(?:\\(?:textbf|textsc|underline|emph|textit)\s*\{|\{\\(?:bf|bfseries|itshape|em|it)\b)", raw)
        inner = None
        if m:
            brace = raw.index("{", m.start())
            end = skip_group(raw, brace)
            inner = latex_to_text(raw[brace + 1:end - 1])
    if not inner:
        return False
    lm = pattern.match(re.sub(r"\s+", " ", inner).strip())
    return bool(lm and not lm.group("after").strip(" :.\u2013\u2014-"))


def _is_heading(line: str, fmt: str) -> bool:
    if fmt == "markdown":
        return bool(re.match(r"^\s{0,3}#{1,6}\s", line)
                    or re.match(r"^\s*(\*\*|__).+(\*\*|__)\s*:?\s*$", line))
    return bool(re.match(r"^\s*\\(?:(?:sub)*section|paragraph|subparagraph|chapter)\*?\s*[\[{]", line)
                or re.match(r"^\s*\\(?:textbf|textsc|underline)\s*\{.*\}\s*:?\s*$", line)
                or re.match(r"^\s*\{\\(?:bf|bfseries|large|Large)\b.*\}\s*$", line))


@dataclass
class _Event:
    kind: str  # "reviewer", "comment", "cenv"
    start: int  # offset of the line (or \begin)
    body: int  # offset where the item text starts
    end: int = -1  # for environments: offset after \end
    content: tuple[int, int] | None = None
    reviewer: str | None = None
    comment_id: str | None = None
    first: str = ""  # rest of the heading line (plain text)


def _label_end(raw: str, word: re.Pattern) -> int:
    m = word.search(raw)
    if not m:
        return len(raw)
    t = _RAW_TAIL.match(raw, m.end())
    return t.end() if t else m.end()


def _reviewer_name(rev: str) -> str:
    return rev.upper() if not rev.isdigit() else rev


def _scan(text: str, start: int, end: int, fmt: str) -> list[_Event]:
    events: list[_Event] = []
    covered: list[tuple[int, int]] = []
    if fmt == "latex":
        pat = re.compile(r"\\begin\s*\{(" + "|".join(sorted(COMMENT_ENVS)) + r")\}")
        for m in pat.finditer(text, start, end):
            if any(a <= m.start() < b for a, b in covered):
                continue
            opt, j = read_optional(text, m.end())
            if opt is None:
                arg, j2 = read_group(text, m.end())
                if arg is not None and len(arg) < 20 and re.fullmatch(r"\s*[\w.\-# ]+\s*", arg):
                    opt, j = arg, j2
            cend, after = find_env_end(text, m.end(), m.group(1))
            ev = _Event("cenv", m.start(), after, after, (j, cend))
            if opt:
                ev.comment_id = re.sub(r"^\s*(?:comment|point)?\s*#?\s*", "", opt.strip(), flags=re.I)
            events.append(ev)
            covered.append((m.start(), after))
    pos = start
    in_fence = False
    for raw in text[start:end].split("\n"):
        line_start = pos
        pos += len(raw) + 1
        if fmt == "markdown" and re.match(r"^\s*(```|~~~)", raw):
            in_fence = not in_fence
            continue
        if in_fence or not raw.strip():
            continue
        if any(a <= line_start < b for a, b in covered):
            continue
        plain = _plain_line(raw, fmt)
        if not plain:
            continue
        heading = _is_heading(raw, fmt)
        m = _COMMENT_LABEL.match(plain)
        if m:
            after = m.group("after")
            if heading or not after.strip() or re.match(r"^\s*[(:.)\]\u2013\u2014-]", after) \
                    or _bold_label(raw, fmt, _COMMENT_LABEL):
                rev = m.group("rev1") or m.group("rev3") or m.group("rev4")
                cid = m.group("id1") or m.group("id2") or m.group("id3") or m.group("id4")
                if m.group("rev3") or m.group("rev4"):
                    cid = f"{rev}.{cid}"
                idtxt = m.group("id1") or m.group("id2") or m.group("id3") or m.group("id4")
                kw = re.search(r"(?i)" + _COMMENT_WORDS + r"|\bR(?:ev)?\s*\d", raw)
                at = raw.find(idtxt, kw.start() if kw else 0)
                first = raw[at + len(idtxt):] if at >= 0 else ""
                first = re.sub(r"^(?:\s*\([^)\n]{0,60}\))?(?:\s|[:.\u2013\u2014\-)\]}]|\*\*|__|\*|_)*", "", first)
                events.append(_Event("comment", line_start, pos, reviewer=_reviewer_name(rev) if rev else None,
                                     comment_id=cid, first=first.strip()))
                continue
        m = _REVIEWER_HEAD.match(plain)
        if m:
            after = re.sub(r"^['\u2019]s\b", "", m.group("after").strip())
            after = re.sub(r"\b(?:comments?|remarks?|reports?)\b", "", after, flags=re.I)
            if not after.strip(" :.,-\u2013\u2014()#"):
                events.append(_Event("reviewer", line_start, pos, reviewer=_reviewer_name(m.group("rev"))))
                continue
        m = _EDITOR_HEAD.match(plain)
        if m:
            kind = (m.group("kind") or "").strip().capitalize()
            events.append(_Event("reviewer", line_start, pos, reviewer=f"{kind} editor".strip().capitalize()
                                 if kind else "Editor"))
    events.sort(key=lambda e: e.start)
    return events


# ---------------------------------------------------------------------------------------------
# Splitting an item into comment and response


def _response_split(body: str, fmt: str) -> tuple[str, str] | None:
    """Find a "Response:" style label at the start of a line. Returns (comment, response)."""
    pos = 0
    in_fence = False
    for raw in body.split("\n"):
        line_start = pos
        pos += len(raw) + 1
        if fmt == "markdown" and re.match(r"^\s*(```|~~~)", raw):
            in_fence = not in_fence
            continue
        if in_fence or not raw.strip():
            continue
        plain = _plain_line(re.sub(r"^\s*>\s?", "", raw) if fmt == "markdown" else raw, fmt)
        if _RESPONSE_LABEL.match(plain) or _bold_label(raw, fmt, _RESPONSE_WORD_ONLY):
            cut = _label_end(raw, _RAW_RESPONSE_WORD)
            return body[:line_start], body[line_start + cut:]
    return None


def _leading_quote_split(body: str, fmt: str) -> tuple[str, str] | None:
    """A comment quoted at the top of the item (Markdown "> ..." lines or a quote environment)."""
    stripped = body.lstrip()
    lead = len(body) - len(stripped)
    if fmt == "markdown":
        lines = stripped.split("\n")
        if not lines or not lines[0].startswith(">"):
            return None
        k = 0
        while k < len(lines) and (lines[k].startswith(">") or (lines[k].strip() == "" and k + 1 < len(lines)
                                                               and lines[k + 1].startswith(">"))):
            k += 1
        cut = lead + sum(len(x) + 1 for x in lines[:k])
        return body[:cut], body[cut:]
    m = re.match(r"\\begin\s*\{(quote|quotation|tcolorbox|mdframed|itshape)\}", stripped)
    if not m:
        return None
    _, after = find_env_end(stripped, m.end(), m.group(1))
    return body[:lead + after], body[lead + after:]


# ---------------------------------------------------------------------------------------------
# Quoted passages in a response


@dataclass
class _Span:
    start: int
    end: int
    content: str
    kind: str


def _to_plain(raw: str, fmt: str, placeholder: str) -> str:
    """Plain text of a letter fragment. ``placeholder`` "\u2026" means: for display."""
    if fmt == "latex":
        text = latex_to_text(raw, placeholder, keep_math=placeholder == "\u2026")
    else:
        text = _md_to_text(raw, placeholder)
    return re.sub(r"\s+", " ", text).strip()


def _md_to_text(raw: str, placeholder: str) -> str:
    t = re.sub(r"<!--.*?-->", " ", raw, flags=re.S)
    t = re.sub(r"^\s*(```|~~~).*$", " ", t, flags=re.M)
    t = re.sub(r"^\s*>\s?", "", t, flags=re.M)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"<sup>(.*?)</sup>", r"^\1 ", t)
    t = re.sub(r"</?sub>", " ", t)
    t = html.unescape(t)
    marks: list[str] = []

    def stash(kind: str, source: str) -> str:  # out of reach of the Markdown rules below
        marks.append(carry(placeholder, kind, source))
        return f" \ue004{len(marks) - 1}\ue005 "

    t = re.sub(r"\$\$(.+?)\$\$", lambda m: stash("math", m.group(1)), t, flags=re.S)
    t = re.sub(r"(?<![\\$])\$((?!\s)[^$\n]+?(?<!\s))\$", lambda m: stash("math", m.group(1)), t)
    t = re.sub(r"\\(cite[pt]?|ref|eqref|cref|Cref|autoref)\{([^}]*)\}",
               lambda m: stash("cite" if "cite" in m.group(1) else "ref", re.sub(r"\s+", "", m.group(2))), t)
    t = t.replace("**", "").replace("__", "").replace("`", "")
    t = re.sub(r"(?<!\w)[*_](?=\S)(.+?)(?<=\S)[*_](?!\w)", r"\1", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
    return re.sub(" \ue004(\\d+)\ue005 ", lambda m: marks[int(m.group(1))], t)


def _strip_wrapping_quotes(s: str) -> str:
    s = s.strip()
    pairs = [("``", "''"), ('"', '"'), ("\u201c", "\u201d"), ("\u2018", "\u2019"), ("*", "*"), ("_", "_")]
    changed = True
    while changed:
        changed = False
        for a, b in pairs:
            if len(s) > len(a) + len(b) and s.startswith(a) and s.endswith(b) and a not in s[len(a):-len(b)]:
                s = s[len(a):-len(b)].strip()
                changed = True
        for cmd in ("textit", "emph", "textsl", "enquote", "itshape"):
            m = re.fullmatch(r"\\" + cmd + r"\s*\{(.*)\}", s, re.S)
            if m and skip_group(s, s.index("{")) == len(s):
                s = m.group(1).strip()
                changed = True
    return s


def _quote_spans(text: str, fmt: str) -> list[_Span]:
    spans: list[_Span] = []

    def add(start: int, end: int, cstart: int, cend: int, kind: str) -> None:
        content = text[cstart:cend]
        if content.strip():
            spans.append(_Span(start, end, content, kind))

    if fmt == "latex":
        for m in re.finditer(r"\\begin\s*\{(quote|quotation)\}", text):
            cend, after = find_env_end(text, m.end(), m.group(1))
            add(m.start(), after, m.end(), cend, "quote environment")
        for m in re.finditer(r"``", text):
            close = text.find("''", m.end())
            if close != -1 and close - m.end() < 4000 and "\n\n" not in text[m.end():close]:
                add(m.start(), close + 2, m.end(), close, "``...''")
        for m in re.finditer(r"\\(textit|emph|textsl|enquote)\s*\{", text):
            end = skip_group(text, m.end() - 1)
            add(m.start(), end, m.end(), end - 1, "\\" + m.group(1))
    else:
        for m in re.finditer(r"(?:^[ \t]*>.*(?:\n|$))+", text, re.M):
            add(m.start(), m.end(), m.start(), m.end(), "blockquote")
        for m in re.finditer(r"(?<![*\w])([*_])(?![*_\s])(.+?)(?<![\s*_])\1(?![*\w])", text, re.S):
            if len(m.group(2).split()) >= 3 and "\n\n" not in m.group(2):
                add(m.start(), m.end(), m.start(2), m.end(2), "italics")
    for m in re.finditer(r"\u201c([^\u201d]+)\u201d", text):
        if "\n\n" not in m.group(1):
            add(m.start(), m.end(), m.start(1), m.end(1), "\u201c...\u201d")
    for m in re.finditer(r'(?<![\w\\])"([^"]+)"', text):
        if "\n\n" not in m.group(1):
            add(m.start(), m.end(), m.start(1), m.end(1), '"..."')
    # Keep the outermost of nested spans.
    spans.sort(key=lambda s: (s.start, -s.end))
    out: list[_Span] = []
    for s in spans:
        if out and s.start < out[-1].end:
            continue
        out.append(s)
    return out


_VERBS_CHANGE = r"(?:changed|revised|modified|amended|rewritten|reworded|rephrased|updated|corrected|replaced|edited|expanded|extended|clarified|reformulated)"
# "we", then a few words such as "agree and have" or "have now also", then the verb.
_WE = (r"we\s+(?:(?:and|have|has|now|also|therefore|thus|hence|accordingly|further|then|agree|fully|"
       r"indeed|so|consequently|subsequently)\s+){0,4}")
_NEW_TRIGGERS = [
    r"now\s+reads?(?:\s+as\s+follows)?",
    r"now\s+(?:states?|says|writes|runs)",
    r"reads\s+as\s+follows",
    r"(?:has|have)\s+been\s+" + _VERBS_CHANGE + r"\s+(?:to|as|into|with|by)(?:\s+read)?",
    r"(?:was|were|is|are)\s+(?:now\s+)?" + _VERBS_CHANGE + r"\s+(?:to|as|into|with|by)(?:\s+read)?",
    r"(?:is|are)\s+now",
    _WE + r"(?:added|inserted|included|appended|introduced|written|wrote)",
    _WE + r"(?:" + _VERBS_CHANGE + r"|changed)\s+(?:it|this|the\s+\w+(?:\s+\w+)?)\s+(?:to|as|into)(?:\s+read)?",
    r"(?:has|have)\s+been\s+(?:added|inserted|included|appended|introduced)",
    r"(?:was|were)\s+(?:added|inserted|included|appended|introduced)",
    r"(?:added|inserted|included)\s+the\s+following",
    r"as\s+follows",
    r"we\s+now\s+(?:write|state|say)",
    r"to\s+read",
    r"(?:the\s+)?(?:revised|new|updated|amended|added)\s+(?:text|sentences?|paragraphs?|passages?|version|wording)\s+(?:is|reads|now\s+reads)",
]
_OLD_TRIGGERS = [
    r"(?:previously|originally|formerly|earlier)\s+(?:read|reads|said|stated|was|were)",
    r"the\s+(?:original|old|previous|former)\s+(?:text|sentences?|wording|version|passage|statement)(?:\s+(?:was|read|reads|is))?",
    _WE + r"(?:removed|deleted|dropped|omitted)",
    r"(?:has|have)\s+been\s+(?:removed|deleted|dropped|omitted)",
    r"(?:was|were)\s+(?:removed|deleted|dropped|omitted)",
]
_PAIR_VERB = re.compile(r"\b(?:changed|revised|replaced|reworded|rephrased|corrected|modified|amended|substituted|updated)\b"
                        r"(?:\s+(?:the\s+)?(?:\w+\s*){0,2})?(?:\s+from)?\s*:?\s*$", re.I)
_PAIR_JOIN = re.compile(r"\s*,?\s*(?:to|with|by|into|for)(?:\s+(?:read|the\s+\w+))?\s*:?\s*$", re.I)
_ARROW = re.compile(r"^\s*(?:->|-->|\u2192|\u27f6|=>|\$\\(?:to|rightarrow|longrightarrow)\$|\\(?:to|rightarrow)\b)\s*$")
# Verbs after which a quote may be the old or the new wording ("we corrected "teh""): the quote
# counts as new text only after a colon, "as follows" or "to read".
_NEW_COLON_TRIGGERS = [
    _WE + r"(?:rewritten|rewrote|rephrased|reworded|revised|modified|amended|corrected|updated|extended|"
          r"expanded|clarified|changed|edited|improved|elaborated)",
]
_NEW_RE = re.compile(r"\b(?:" + "|".join(_NEW_TRIGGERS) + r")\b", re.I)
_NEW_COLON_RE = re.compile(r"\b(?:" + "|".join(_NEW_COLON_TRIGGERS) + r")\b", re.I)
_COLON_GAP = re.compile(r":\s*(?:\*\*|__|\}|\\\\)?\s*$|\b(?:as\s+follows|to\s+read|now\s+reads?|reads)\b", re.I)
_OLD_RE = re.compile(r"\b(?:" + "|".join(_OLD_TRIGGERS) + r")\b", re.I)
_PASSIVE_RE = re.compile(r"^(?:has|have|was|were|is|are)\b", re.I)
_ABBREV = {"p", "pp", "l", "ll", "sec", "secs", "sect", "fig", "figs", "eq", "eqs", "e.g", "i.e",
           "cf", "al", "vs", "no", "nos", "ref", "refs", "approx", "resp", "ch", "tab", "app"}


def _gap_ok(gap: str, limit: int) -> bool:
    """Text between a phrase and its quote: short and within the same sentence."""
    if len(gap) > limit:
        return False
    for m in re.finditer(r"(\w*)[.!?]\s+(?=[A-Z])", gap):
        if m.group(1).lower() not in _ABBREV and not m.group(1).isdigit():
            return False
    return not re.search(r"\n\s*\n", gap) or gap.strip().endswith(":")


def _sentence_start(text: str, pos: int) -> int:
    start = 0
    for m in re.finditer(r"(\w*)[.!?]\s+(?=[A-Z(\\`\"\u201c])|\n\s*\n", text[:pos]):
        word = m.group(1) if m.lastindex else ""
        if word is None or (word.lower() not in _ABBREV and not word.isdigit()):
            start = m.end()
    return start


def _sentence_end(text: str, pos: int, limit: int = 120) -> int:
    seg = text[pos:pos + limit]
    for m in re.finditer(r"(\w*)[.!?](?:\s|$)|\n\s*\n", seg):
        word = m.group(1) if m.lastindex else ""
        if word is None or (word.lower() not in _ABBREV and not word.isdigit()):
            return pos + m.end()
    return pos + len(seg)


def _heuristic_quotes(text: str, fmt: str) -> list[tuple[str, _Span, str, list[Ref]]]:
    """Quotes tied to a phrase such as "now reads" or "we added". Returns (role, span, how, refs)."""
    spans = _quote_spans(text, fmt)
    used: set[int] = set()
    found: list[tuple[str, _Span, str, list[Ref]]] = []

    def inside(pos: int) -> bool:
        return any(s.start <= pos < s.end for s in spans)

    def refs_for(idx: int, trigger_pos: int) -> list[Ref]:
        s = spans[idx]
        lo = _sentence_start(text, min(trigger_pos, s.start))
        before = text[lo:s.start]
        after = text[s.end:_sentence_end(text, s.end)]
        nxt = next((t.start for t in spans if t.start >= s.end), None)
        if nxt is not None:
            after = text[s.end:min(s.end + len(after), nxt)]
        return parse_refs(_strip_quotes_from(before, spans, lo) + " " + after)

    # "changed "A" to "B"", ""A" -> "B"", ""A" has been changed to "B"".
    for i in range(len(spans) - 1):
        a, b = spans[i], spans[i + 1]
        if i in used or i + 1 in used:
            continue
        between = text[a.end:b.start]
        before = text[max(0, a.start - 60):a.start]
        pv = _PAIR_VERB.search(before)
        arrow = _ARROW.match(between)
        joined = _PAIR_JOIN.search(between) and len(between) < 40
        passive = re.match(r"^\s*,?\s*(?:has|have|was|were|is|are)\s+(?:now\s+)?(?:been\s+)?" + _VERBS_CHANGE
                           + r"\s+(?:to|with|by|into|as)(?:\s+read)?\s*:?\s*$", between, re.I)
        if arrow or (pv and joined) or passive:
            how = "arrow" if arrow else ("phrase \"" + re.sub(r"\s+", " ", (pv.group(0) if pv else between).strip()) + "\"")
            found.append(("old", a, how, refs_for(i, a.start)))
            found.append(("new", b, how, refs_for(i + 1, a.start)))
            used.update({i, i + 1})

    triggers = []
    for role, rx, colon in (("old", _OLD_RE, False), ("new", _NEW_RE, False), ("new", _NEW_COLON_RE, True)):
        for m in rx.finditer(text):
            if not inside(m.start()):
                triggers.append((m.start(), m.end(), role, m.group(0), colon))
    triggers.sort()
    for tstart, tend, role, phrase, colon in triggers:
        how = 'phrase "' + re.sub(r"\s+", " ", phrase) + '"'
        nxt = next((k for k, s in enumerate(spans) if s.start >= tend), None)
        prev = next((k for k in range(len(spans) - 1, -1, -1) if spans[k].end <= tstart), None)
        passive = bool(_PASSIVE_RE.match(phrase))
        order = []
        if passive and role == "old":
            order = [("prev", prev), ("next", nxt)]
        elif passive:
            order = [("next", nxt), ("prev", prev)]
        else:
            order = [("next", nxt)]
        for direction, k in order:
            if k is None or k in used:
                continue
            gap = text[tend:spans[k].start] if direction == "next" else text[spans[k].end:tstart]
            if direction == "next" and any(tend <= s.start < spans[k].start for s in spans):
                continue
            if colon and (direction != "next" or not _COLON_GAP.search(gap)):
                continue
            if _gap_ok(gap, 160 if direction == "next" else 40):
                found.append((role, spans[k], how, refs_for(k, tstart)))
                used.add(k)
                break
    found.sort(key=lambda f: f[1].start)
    return found


def _strip_quotes_from(segment: str, spans: list[_Span], offset: int) -> str:
    out = list(segment)
    for s in spans:
        a, b = s.start - offset, s.end - offset
        if b <= 0 or a >= len(segment):
            continue
        for k in range(max(a, 0), min(b, len(segment))):
            out[k] = " "
    return "".join(out)


def _blank(text: str, a: int, b: int) -> str:
    return text[:a] + re.sub(r"[^\n]", " ", text[a:b]) + text[b:]


def _explicit_quotes(text: str, fmt: str) -> tuple[list[tuple[str, str, str, str]], str, list[str]]:
    """Quotes marked with the documented convention.

    Returns (list of (role, raw content, how, location text), text with those parts blanked
    out, location texts given with "Location:" / ``\\location{}``).
    """
    found: list[tuple[int, str, str, str, str]] = []
    locations: list[str] = []
    if fmt == "latex":
        for envs, role in ((NEW_ENVS, "new"), (OLD_ENVS, "old")):
            pat = re.compile(r"\\begin\s*\{(" + "|".join(sorted(envs)) + r")\}")
            while True:
                m = pat.search(text)
                if not m:
                    break
                loc, j = read_optional(text, m.end())
                cend, after = find_env_end(text, m.end(), m.group(1))
                found.append((m.start(), role, text[j:cend], f"environment {m.group(1)}", loc or ""))
                text = _blank(text, m.start(), after)
        for names, role in ((NEW_MACROS, "new"), (OLD_MACROS, "old")):
            pat = re.compile(r"\\(" + "|".join(sorted(names)) + r")\b(?!\s*\{\s*\})")
            while True:
                m = pat.search(text)
                if not m:
                    break
                loc, j = read_optional(text, m.end())
                content, j2 = read_group(text, j)
                if content is None:
                    text = _blank(text, m.start(), m.end())
                    continue
                found.append((m.start(), role, content, f"macro \\{m.group(1)}", loc or ""))
                text = _blank(text, m.start(), j2)
        while True:
            m = re.search(r"\\location\s*\{", text)
            if not m:
                break
            end = skip_group(text, m.end() - 1)
            locations.append(text[m.end():end - 1])
            text = _blank(text, m.start(), end)
    else:
        while True:
            m = re.search(r"^[ \t]*(```|~~~)[ \t]*(revised|new|original|old)\b([^\n]*)\n", text, re.M | re.I)
            if not m:
                break
            close = re.compile(r"^[ \t]*" + re.escape(m.group(1)) + r"[ \t]*$", re.M).search(text, m.end())
            cend = close.start() if close else len(text)
            after = close.end() if close else len(text)
            role = "new" if m.group(2).lower() in ("revised", "new") else "old"
            found.append((m.start(), role, text[m.end():cend], f"fenced block {m.group(2).lower()}",
                          m.group(3).strip()))
            text = _blank(text, m.start(), after)

    # Label lines: "Revised text (p. 5, lines 3-4):", "Original text:", "Location: ...".
    pos = 0
    lines = text.split("\n")
    k = 0
    offsets = []
    for line in lines:
        offsets.append(pos)
        pos += len(line) + 1
    while k < len(lines):
        raw = lines[k]
        plain = _plain_line(re.sub(r"^\s*>\s?", "", raw) if fmt == "markdown" else raw, fmt)
        m_loc = LOCATION_LABEL.match(plain)
        if m_loc:
            locations.append(m_loc.group("loc"))
            text = _blank(text, offsets[k], offsets[k] + len(raw))
            k += 1
            continue
        m = NEW_LABEL.match(plain) or OLD_LABEL.match(plain)
        if not m:
            k += 1
            continue
        role = "new" if NEW_LABEL.match(plain) else "old"
        label = plain[:m.end()].strip()
        loc = m.group("loc") or ""
        # Raw position after the label's colon.
        colon = raw.find(":")
        rest = raw[colon + 1:] if colon != -1 else ""
        rest = re.sub(r"^\s*(?:\*\*|__|\}|\*|_)+", "", rest)
        start_off = offsets[k]
        content_parts = []
        if rest.strip():
            content_parts.append(rest)
            end_line = k + 1
            # A quote that continues on following lines until a blank line.
            while end_line < len(lines) and lines[end_line].strip() and not _is_label_line(lines[end_line], fmt):
                content_parts.append(lines[end_line])
                end_line += 1
        else:
            end_line = k + 1
            while end_line < len(lines) and not lines[end_line].strip():
                end_line += 1
            if end_line < len(lines):
                nxt = lines[end_line]
                if fmt == "markdown" and nxt.lstrip().startswith(">"):
                    while end_line < len(lines) and lines[end_line].lstrip().startswith(">"):
                        content_parts.append(re.sub(r"^\s*>\s?", "", lines[end_line]))
                        end_line += 1
                elif fmt == "markdown" and re.match(r"^\s*(```|~~~)", nxt):
                    fence = nxt.strip()[:3]
                    end_line += 1
                    while end_line < len(lines) and not lines[end_line].strip().startswith(fence):
                        content_parts.append(lines[end_line])
                        end_line += 1
                    end_line += 1
                elif fmt == "latex" and re.match(r"^\s*\\begin\s*\{(quote|quotation)\}", nxt):
                    joined = "\n".join(lines[end_line:])
                    mq = re.match(r"^\s*\\begin\s*\{(quote|quotation)\}", joined)
                    cend, after = find_env_end(joined, mq.end(), mq.group(1))
                    content_parts.append(joined[mq.end():cend])
                    end_line += joined[:after].count("\n") + 1
                else:
                    while end_line < len(lines) and lines[end_line].strip() and not _is_label_line(lines[end_line], fmt):
                        content_parts.append(lines[end_line])
                        end_line += 1
        if end_line < len(lines):
            # "Location: ..." on the line right after a quote belongs to that quote.
            nxt = _plain_line(re.sub(r"^\s*>\s?", "", lines[end_line]) if fmt == "markdown" else lines[end_line], fmt)
            m_after = LOCATION_LABEL.match(nxt)
            if m_after and not loc:
                loc = m_after.group("loc")
                end_line += 1
        end_off = offsets[end_line] if end_line < len(lines) else len(text)
        content = "\n".join(content_parts)
        if content.strip():
            found.append((start_off, role, content, f'label "{label}"', loc))
        text = _blank(text, start_off, min(end_off, len(text)))
        k = max(end_line, k + 1)
    found.sort(key=lambda f: f[0])
    return [(role, content, how, loc) for _, role, content, how, loc in found], text, locations


def _is_label_line(raw: str, fmt: str) -> bool:
    """A line that starts something else: a quote label, a location, a response or a comment."""
    plain = _plain_line(re.sub(r"^\s*>\s?", "", raw) if fmt == "markdown" else raw, fmt)
    if NEW_LABEL.match(plain) or OLD_LABEL.match(plain) or LOCATION_LABEL.match(plain) or _RESPONSE_LABEL.match(plain):
        return True
    m = _COMMENT_LABEL.match(plain)
    return bool(m and (not m.group("after").strip() or re.match(r"^\s*[(:.)\]\u2013\u2014-]", m.group("after"))))


def _make_quote(role: str, raw: str, fmt: str, how: str, refs: list[Ref]) -> Quote | None:
    raw = _strip_wrapping_quotes(raw)
    text = _strip_wrapping_quotes(_to_plain(raw, fmt, "\u2026"))
    match_text = _to_plain(raw, fmt, PLACEHOLDER)
    if not re.search(r"\w", text):
        return None
    return Quote(role, text, match_text, how, refs)


def _quotes_for(response_raw: str, fmt: str, heuristics: bool) -> tuple[list[Quote], list[Ref]]:
    explicit, rest, locations = _explicit_quotes(response_raw, fmt)
    quotes: list[Quote] = []
    loc_refs = [r for loc in locations for r in parse_refs(loc)]
    for role, content, how, loc in explicit:
        q = _make_quote(role, content, fmt, how, parse_refs(loc) or list(loc_refs))
        if q:
            quotes.append(q)
    if heuristics:
        for role, span, how, refs in _heuristic_quotes(rest, fmt):
            q = _make_quote(role, span.content, fmt, how, refs)
            if q:
                quotes.append(q)
    unquoted = rest
    for s in _quote_spans(rest, fmt):
        unquoted = _blank(unquoted, s.start, s.end)
    item_refs = parse_refs(_to_plain(unquoted, fmt, ""))
    for q in quotes:
        for r in q.refs:
            if all((r.kind, r.start, r.end) != (x.kind, x.start, x.end) for x in item_refs):
                item_refs.append(r)
    for r in loc_refs:
        if all((r.kind, r.start, r.end) != (x.kind, x.start, x.end) for x in item_refs):
            item_refs.append(r)
    return quotes, item_refs


# ---------------------------------------------------------------------------------------------


def detect_format(path: str) -> str:
    suffix = Path(path).suffix.lower()
    if suffix in (".tex", ".ltx", ".latex"):
        return "latex"
    return "markdown"


def parse_letter(source: str, fmt: str = "markdown") -> list[Item]:
    """Split a response letter into items. ``fmt`` is "latex" or "markdown"."""
    if fmt not in ("latex", "markdown"):
        raise LetterError(f"unknown letter format {fmt!r}")
    if fmt == "latex":
        text = strip_comments(source)
        _, start = document_body(text)
        m = re.search(r"\\end\s*\{document\}", text[start:])
        end = start + m.start() if m else len(text)
    else:
        text = re.sub(r"<!--.*?-->", lambda m: re.sub(r"[^\n]", " ", m.group(0)), source, flags=re.S)
        start, end = 0, len(text)

    events = _scan(text, start, end, fmt)
    items: list[Item] = []
    reviewer: str | None = None
    counters: dict[str | None, int] = {}
    hows: list[str | None] = []
    k = 0
    while k < len(events):
        ev = events[k]
        if ev.kind == "reviewer":
            reviewer = ev.reviewer
            k += 1
            continue
        nxt = events[k + 1] if k + 1 < len(events) else None
        region_end = nxt.start if nxt else end
        cenv = None
        if ev.kind == "comment" and nxt is not None and nxt.kind == "cenv" \
                and not _to_plain(text[ev.body:nxt.start], fmt, "").strip():
            # A heading followed by a comment environment: one item.
            cenv = nxt
            k += 1
            nxt = events[k + 1] if k + 1 < len(events) else None
            region_end = nxt.start if nxt else end
        elif ev.kind == "cenv":
            cenv = ev
        rev = ev.reviewer or reviewer
        cid = ev.comment_id or (cenv.comment_id if cenv else None)
        auto = False
        if cid is None:
            counters[rev] = counters.get(rev, 0) + 1
            cid = str(counters[rev])
            auto = True
        line = text.count("\n", 0, ev.start) + 1

        comment_raw: str
        response_raw: str | None
        how = None
        body_start = cenv.end if cenv else ev.body
        region = text[body_start:region_end]
        if cenv is not None:
            comment_raw = text[cenv.content[0]:cenv.content[1]]
            replies = _reply_envs(region) if fmt == "latex" else []
            how = "env"
            if replies:
                response_raw = "\n".join(replies)
            else:
                split = _response_split(region, fmt)
                response_raw = split[1] if split else region
        else:
            body = (ev.first + "\n" if ev.first else "") + region
            replies = _reply_envs(body) if fmt == "latex" else []
            split = _response_split(body, fmt)
            if replies:
                first_reply = re.search(r"\\begin\s*\{(" + "|".join(sorted(REPLY_ENVS)) + r")\}", body)
                comment_raw = body[:first_reply.start()]
                response_raw = "\n".join(replies)
                how = "env"
            elif split:
                comment_raw, response_raw = split
                how = "label"
            else:
                lead = _leading_quote_split(body, fmt)
                if lead:
                    comment_raw, response_raw = lead
                else:
                    comment_raw, response_raw = body, None
        item = Item(reviewer=rev, comment_id=cid, comment=_to_plain(comment_raw, fmt, "\u2026"),
                    response=None, line=line, auto_id=auto)
        if response_raw is not None:
            item.response = _to_plain(response_raw, fmt, "\u2026")
            item.quotes, item.refs = _quotes_for(response_raw, fmt, heuristics=True)
        else:
            # Without a clear response, only the explicit convention is trusted.
            body_raw = (ev.first + "\n" if ev.first else "") + region
            item.quotes, _ = _quotes_for(body_raw, fmt, heuristics=False)
            item.refs = [r for q in item.quotes for r in q.refs]
        items.append(item)
        hows.append(how)
        k += 1
    # In a letter that marks its responses, an item without a marker has no response.
    marked = sum(1 for h in hows if h)
    if marked >= 2 and marked * 2 >= len(items):
        for item in items:
            if item.response is None and not item.quotes:
                item.response = ""
                item.no_response_label = True
    return items


def _reply_envs(text: str) -> list[str]:
    out = []
    pat = re.compile(r"\\begin\s*\{(" + "|".join(sorted(REPLY_ENVS)) + r")\}")
    pos = 0
    while True:
        m = pat.search(text, pos)
        if not m:
            break
        _, j = read_optional(text, m.end())
        cend, after = find_env_end(text, m.end(), m.group(1))
        out.append(text[j:cend])
        pos = after
    return out


def read_letter(path: str, fmt: str | None = None) -> list[Item]:
    p = Path(path)
    if not p.is_file():
        raise LetterError(f"{path}: no such file")
    return parse_letter(p.read_text(encoding="utf-8", errors="replace"), fmt or detect_format(path))

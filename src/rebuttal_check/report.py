"""Render check results as terminal text, Markdown or JSON."""

from __future__ import annotations

import json
import textwrap
from collections import Counter

from .checks import CODES, FAILING, NOT_CHECKABLE, OK, STATUSES, ItemResult

_WIDTH = 24


def summary(results: list[ItemResult]) -> dict:
    counts = Counter(r.status for r in results)
    return {"items": len(results), "failed": sum(counts[s] for s in FAILING),
            **{CODES[s]: counts[s] for s in STATUSES}}


def _headline(results: list[ItemResult], letter: str, revised: list[str]) -> str:
    s = summary(results)
    parts = [f"{s['items']} item(s)", f"{s['ok']} ok", f"{s['failed']} failed"]
    if s["not_checkable"]:
        parts.append(f"{s['not_checkable']} not checkable")
    against = f" against {', '.join(revised)}" if revised else ""
    return f"{letter}{against}: " + ", ".join(parts)


def _lines_for(r: ItemResult) -> list[str]:
    out = []
    for f in r.findings:
        tag = "" if f.status == OK else f"[{f.status}] "
        out.append(tag + f.message)
        if f.closest:
            out.append(f'    closest passage: "{f.closest}"')
        if f.differences:
            out.append("    differences: " + "; ".join(f.differences))
    for n in r.notes:
        out.append(f"note: {n}")
    return out


def render_text(results: list[ItemResult], letter: str, revised: list[str],
                warnings: list[str] | None = None) -> str:
    lines = [_headline(results, letter, revised)]
    lines += [f"warning: {w}" for w in warnings or []]
    lines.append("")
    for r in results:
        status = r.status if r.status in (OK, NOT_CHECKABLE) else r.status.upper()
        lines.append(f"{status:<{_WIDTH}}{r.item.label}  (letter line {r.item.line})")
        for detail in _lines_for(r):
            cont = detail.startswith("    ")
            first = " " * (_WIDTH + 4) if cont else " " * _WIDTH + "- "
            lines.extend(textwrap.wrap(detail.strip(), 100, initial_indent=first,
                                       subsequent_indent=" " * (_WIDTH + 4),
                                       break_long_words=False, break_on_hyphens=False))
    return "\n".join(lines) + "\n"


def _md_escape(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def render_markdown(results: list[ItemResult], letter: str, revised: list[str],
                    warnings: list[str] | None = None) -> str:
    out = [f"**{_md_escape(_headline(results, letter, revised))}**", ""]
    out += [f"- warning: {_md_escape(w)}" for w in warnings or []]
    if warnings:
        out.append("")
    out += ["| # | Item | Letter line | Status | Details |", "|---|---|---|---|---|"]
    for k, r in enumerate(results, 1):
        details = "<br>".join(_md_escape(d.strip()) for d in _lines_for(r))
        status = r.status if r.status in (OK, NOT_CHECKABLE) else f"**{r.status}**"
        out.append(f"| {k} | {_md_escape(r.item.label)} | {r.item.line} | {status} | {details} |")
    return "\n".join(out) + "\n"


def render_json(results: list[ItemResult], letter: str, revised: list[str], original: list[str],
                warnings: list[str] | None = None) -> str:
    data = {"letter": letter, "revised": revised, "original": original, "summary": summary(results),
            "warnings": warnings or [], "items": [r.to_dict() for r in results]}
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"

"""Command line interface."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .checks import FAILING, NOT_CHECKABLE, Settings, check_items
from .letter import LetterError, detect_format, read_letter
from .manuscript import ManuscriptError, load
from .report import render_json, render_markdown, render_text


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="rebuttal-check",
        description="Check that the changes a response letter claims are really in the revised manuscript.",
    )
    p.add_argument("letter", help="response letter (.tex for LaTeX; .md, .markdown or .txt for Markdown)")
    p.add_argument("-r", "--revised", nargs="+", action="extend", default=[], metavar="FILE",
                   help="revised manuscript: one or more .tex files and/or one PDF")
    p.add_argument("--original", nargs="+", action="extend", default=[], metavar="FILE",
                   help="original manuscript (.tex and/or PDF), to confirm quoted old text was there before")
    p.add_argument("--letter-format", choices=["auto", "latex", "markdown"], default="auto",
                   help="how to read the letter (default: from the file extension)")
    p.add_argument("-f", "--format", choices=["text", "markdown", "json"], default="text",
                   help="output format (default: text)")
    p.add_argument("-o", "--output", metavar="FILE", help="write the report to FILE instead of standard output")
    p.add_argument("--similarity", type=float, default=0.8, metavar="X",
                   help="similarity (0-1) from which a near miss is reported as 'wording differs' "
                        "rather than 'missing' (default: 0.8)")
    p.add_argument("--min-words", type=int, default=4, metavar="N",
                   help="quotes with fewer words are not checked (default: 4)")
    p.add_argument("--page-offset", type=int, default=0, metavar="N",
                   help="PDF page = page cited in the letter + N (default: 0)")
    p.add_argument("--line-tolerance", type=int, default=1, metavar="N",
                   help="accept line references that are off by up to N lines (default: 1)")
    p.add_argument("--strict", action="store_true", help="also exit 1 when an item is not checkable")
    p.add_argument("--parse-only", action="store_true",
                   help="only show how the letter was read (as JSON); no manuscript needed")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:  # quotes may contain characters a legacy console encoding cannot show
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
    fmt = None if args.letter_format == "auto" else args.letter_format
    try:
        items = read_letter(args.letter, fmt)
    except (LetterError, OSError) as exc:
        print(f"rebuttal-check: {exc}", file=sys.stderr)
        return 2
    if not items:
        print(f"rebuttal-check: {args.letter}: no reviewer comments found. Mark each comment with a "
              "heading such as 'Comment 1.2' or 'Reviewer 2, Comment 3', or a comment environment "
              "(see the README).", file=sys.stderr)
        return 2
    if args.parse_only:
        out = json.dumps({"letter": args.letter, "format": fmt or detect_format(args.letter),
                          "items": [it.to_dict() for it in items]}, indent=2, ensure_ascii=False) + "\n"
        _write(out, args.output)
        return 0
    if not args.revised:
        print("rebuttal-check: give the revised manuscript with --revised FILE [FILE ...]", file=sys.stderr)
        return 2
    try:
        revised = load(args.revised)
        original = load(args.original) if args.original else None
    except (ManuscriptError, OSError) as exc:
        print(f"rebuttal-check: {exc}", file=sys.stderr)
        return 2
    settings = Settings(similarity=args.similarity, min_words=args.min_words,
                        page_offset=args.page_offset, line_tolerance=args.line_tolerance)
    results = check_items(items, revised, original, settings)
    warnings = revised.warnings + ([f"original: {w}" for w in original.warnings] if original else [])
    if args.output or args.format != "text":
        for w in warnings:
            print(f"rebuttal-check: warning: {w}", file=sys.stderr)
    if args.format == "json":
        out = render_json(results, args.letter, args.revised, args.original, warnings)
    elif args.format == "markdown":
        out = render_markdown(results, args.letter, args.revised, warnings)
    else:
        out = render_text(results, args.letter, args.revised, warnings)
    _write(out, args.output)
    failing = set(FAILING) | ({NOT_CHECKABLE} if args.strict else set())
    return 1 if any(r.status in failing for r in results) else 0


def _write(text: str, path: str | None) -> None:
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

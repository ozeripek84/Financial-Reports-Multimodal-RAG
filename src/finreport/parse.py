"""From a PDF to pieces that can be searched, in four ways that are compared in evals/run.py.

plain   pypdf: the bare text, cut into pieces of equal length
layout  pdfplumber: text with the columns kept apart by spaces, cut into pieces of equal length
cut     pymupdf4llm: tables as Markdown, but still cut into pieces of equal length
whole   pymupdf4llm: every table is one piece with its title, however long it is
"""

import json
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from . import config
from .fetch import Report, pdf

METHODS = {"plain": "pypdf", "layout": "pdfplumber", "cut": "pymupdf4llm", "whole": "pymupdf4llm"}
TITLE_LINES = 5


@dataclass(frozen=True)
class Piece:
    id: str
    report: str
    page: int  # as printed by a PDF viewer: the first page is 1
    kind: str  # text | table | figure
    text: str


def with_pypdf(path) -> Iterator[str]:
    import pypdf

    for page in pypdf.PdfReader(path).pages:
        yield page.extract_text()


def with_pdfplumber(path) -> Iterator[str]:
    import pdfplumber

    with pdfplumber.open(path) as document:
        for page in document.pages:
            yield page.extract_text(layout=True)
            page.close()


def with_pymupdf4llm(path) -> Iterator[str]:
    import pymupdf4llm

    for page in pymupdf4llm.to_markdown(path, page_chunks=True, show_progress=False, use_ocr=False):
        yield page["text"]


PARSERS: dict[str, Callable] = {
    "pypdf": with_pypdf,
    "pdfplumber": with_pdfplumber,
    "pymupdf4llm": with_pymupdf4llm,
}


def pages(report: str, parser: str) -> list[str]:
    """The text of every page. Parsing is slow, so the result is kept, together with the time it took."""
    kept = config.CACHE / "pages" / parser / f"{report}.json"
    if not kept.exists():
        path, started = pdf(report), time.perf_counter()
        found = [tidy(text) for text in PARSERS[parser](path)]
        kept.parent.mkdir(parents=True, exist_ok=True)
        record = {"seconds": round(time.perf_counter() - started, 1), "pages": found}
        kept.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return json.loads(kept.read_text(encoding="utf-8"))["pages"]


def tidy(text: str) -> str:
    text = re.sub(r"\.{4,}|(?: \.){4,}|…{2,}", " ", text.replace("\u00a0", " "))  # the dots between label and number
    text = re.sub(r"<br>|\*\*|</?[bi]>", " ", text)
    return "\n".join(line.rstrip() for line in text.split("\n") if line.strip())


def split(lines: list[str]) -> Iterator[str]:
    """Pieces of about PIECE_CHARS that overlap a little and end at a line end."""
    piece: list[str] = []
    fresh = False  # does the piece hold more than the overlap?
    for line in lines:
        if fresh and size(piece) + size([line]) > config.PIECE_CHARS:
            yield "\n".join(piece)
            while piece and size(piece) > config.OVERLAP_CHARS:
                piece.pop(0)
            fresh = False
        piece.append(line)
        fresh = True
    if fresh:
        yield "\n".join(piece)


def size(lines: list[str]) -> int:
    """Characters, with a run of spaces counted once: it costs a model hardly more than one space."""
    return sum(len(" ".join(line.split())) + 1 for line in lines)


def blocks(lines: list[str]) -> Iterator[tuple[str, list[str]]]:
    """Separate the tables from the text around them. A table takes the lines above it along as its title."""
    text: list[str] = []
    table: list[str] = []
    for line in [*lines, ""]:
        if line.startswith("|"):
            table.append(line)
            continue
        if table:
            if text:
                yield "text", text
            yield "table", text[-TITLE_LINES:] + table
            text, table = [], []
        if line:
            text.append(line)
    if text:
        yield "text", text


def pieces(report: Report, method: str) -> list[Piece]:
    found = []
    for number, text in enumerate(pages(report.name, METHODS[method]), 1):
        lines = text.split("\n") if text else []
        parts = blocks(lines) if method == "whole" else [("text", lines)]
        for kind, block in parts:
            for part in ["\n".join(block)] if kind == "table" else split(block):
                found.append(Piece(f"{report.name}/{number}/{len(found)}", report.name, number, kind, part))
    return found

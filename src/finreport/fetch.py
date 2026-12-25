"""Download the questions and only the reports they need. Nothing of it is stored in this repository."""

import json
import re
import time
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import httpx

from . import config


@dataclass(frozen=True)
class Report:
    name: str  # for example ADOBE_2015_10K
    company: str
    year: int
    kind: str

    @property
    def title(self) -> str:
        return f"{self.company}, annual report (form 10-K) for fiscal year {self.year}"


def download(path: str) -> Path:
    target = config.DATA / Path(path).name
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        for wait in (2, 10, 30, 60, 0):  # the server turns visitors away when it is busy
            reply = httpx.get(f"{config.SOURCE}/{path}", timeout=120, follow_redirects=True)
            if reply.status_code < 500 or not wait:
                break
            time.sleep(wait)
        reply.raise_for_status()
        part = target.with_suffix(".part")
        part.write_bytes(reply.content)
        part.rename(target)
    return target


def lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@cache
def questions() -> dict[str, dict]:
    return {q["financebench_id"]: q for q in lines(download("data/financebench_open_source.jsonl"))}


@cache
def reports() -> dict[str, Report]:
    """The annual reports of the question set."""
    used = {q["doc_name"] for q in questions().values()}
    found = {}
    for row in lines(download("data/financebench_document_information.jsonl")):
        if row["doc_name"] in used and re.search(r"_10K$", row["doc_name"]):
            found[row["doc_name"]] = Report(row["doc_name"], row["company"], int(row["doc_period"]), "10-K")
    return found


def pdf(name: str) -> Path:
    return download(f"pdfs/{name}.pdf")

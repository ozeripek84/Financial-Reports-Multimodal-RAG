"""The questions, what counts as right, and the counting."""

import json
import re
import statistics
from dataclasses import dataclass
from pathlib import Path

from finreport.fetch import Report, lines, questions, reports

EVALS = Path(__file__).parent
RESULTS = EVALS / "results"


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    report: Report
    gold: float | None = None  # in ones, percent as a fraction; None: the report does not say it
    tolerance: float = 0.0
    evidence: tuple[int, ...] = ()  # pages on which the authors of the question found the answer


def load(name: str) -> list[Question]:
    """`test`: the published questions of selection.json and our own that have no answer. `dev`: for trying things."""
    own = [
        Question(q["id"], q["question"], reports()[q["report"]], *gold(q["question"], q["answer"]), tuple(q["pages"]))
        if q["answer"] is not None
        else Question(q["id"], q["question"], reports()[q["report"]])
        for q in lines(EVALS / ("dev.jsonl" if name == "dev" else "unanswerable.jsonl"))
    ]
    if name == "dev":
        return own
    published = [questions()[i] for i in json.loads((EVALS / "selection.json").read_text())["ids"]]
    return [
        Question(
            q["financebench_id"].removeprefix("financebench_id_"),
            q["question"],
            reports()[q["doc_name"]],
            *gold(q["question"], q["answer"]),
            tuple(sorted({e["evidence_page_num"] + 1 for e in q["evidence"]})),
        )
        for q in published
    ] + own


def gold(question: str, answer: str) -> tuple[float, float]:
    """The published answer as a number, and how far away a right answer may be: 1%, or the rounding they asked for."""
    number = float(re.sub(r"[^\d.-]", "", answer))
    unit = 1.0
    if "%" in answer:
        unit = 0.01
    elif scale := re.search(r"USD (millions|billions)", question):
        unit = {"millions": 1e6, "billions": 1e9}[scale[1]]
    rounded = 0.005 if "two decimal" in question else 0.05 if "one decimal" in question or unit == 1e9 else 0.0
    return number * unit, max(0.01 * abs(number), rounded) * unit * (1 + 1e-9)


def is_right(question: Question, amount: float | None) -> bool:
    return question.gold is not None and amount is not None and abs(amount - question.gold) <= question.tolerance


def outcome(question: Question, found: bool, amount: float | None) -> str:
    """right | wrong | not found, and for a question without an answer: refused | invented"""
    if question.gold is None:
        return "invented" if found else "refused"
    if not found:
        return "not found"
    return "right" if is_right(question, amount) else "wrong"


def summary(rows: list[dict], key: str = "outcome") -> dict:
    counts = {
        name: sum(r[key] == name for r in rows) for name in ("right", "wrong", "not found", "refused", "invented")
    }
    answered = [v for r in rows if r[key] in ("right", "wrong") for v in r["on_page"]]
    return {
        "answerable": counts["right"] + counts["wrong"] + counts["not found"],
        "unanswerable": counts["refused"] + counts["invented"],
        **{name.replace(" ", "_"): n for name, n in counts.items()},
        "numbers_shown": len(answered),
        "numbers_on_page": sum(answered),
        "evidence_read": sum(r["evidence_read"] for r in rows if r[key] in ("right", "wrong", "not found")),
        "tokens_in": median(r["tokens_in"] for r in rows),
        "seconds": median(r["seconds"] for r in rows),
    }


def search_summary(rows: list[dict], parsing: dict) -> dict:
    found = {
        method: {by: sum(row["found"][method][by] for row in rows) for by in ways}
        for method, ways in rows[0]["found"].items()
    }
    speed = {}
    for parser, reports_ in parsing.items():
        pages = sum(r["pages"] for r in reports_.values())
        seconds = sum(r["seconds"] for r in reports_.values())
        speed[parser] = {
            "reports": len(reports_),
            "pages": pages,
            "seconds_per_page": round(seconds / pages, 3),
            "without_text": sum(r["without_text"] for r in reports_.values()),
        }
    return {"asked": len(rows), "all_evidence_pages_found": found, "parsing": speed}


def median(values) -> float:
    return round(statistics.median([*values, 0] if not (values := list(values)) else values), 1)

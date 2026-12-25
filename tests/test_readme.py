"""The tables of the README, from made-up results."""

import pytest
import render_readme as readme


def result(right, wrong, missing, invented=0, **more) -> dict:
    summary = {"answerable": right + wrong + missing, "unanswerable": 2, "right": right, "wrong": wrong}
    return {"summary": summary | {"not_found": missing, "invented": invented}} | more


def test_methods():
    results = {part: result(5, 1, 4) for part in readme.NAMES} | {"whole": result(8, 0, 2, invented=1)}
    lines = readme.render("{{table:methods}}\n{{whole.summary.right}}", results).split("\n")
    assert lines[0].startswith("| 10 questions with an answer, 2 without |")
    assert lines[2].endswith("| 5 (50%) | 4 (40%) | 1 (10%) | 0 |") and lines[5].endswith(
        "| 8 (80%) | 2 (20%) | 0 (0%) | 1 |"
    )
    assert lines[-1] == "8"


def test_every_failure_must_be_explained():
    rows = [{"id": "q1", "outcome": "wrong"}, {"id": "q2", "outcome": "right"}, {"id": "q3", "outcome": "not found"}]
    kinds = {"search": "the search missed it", "read": "the table was misread"}
    notes = {"q1": {"kind": "read"}, "q3": {"kind": "search"}}
    results = {"whole": {"rows": rows}, "failures": {"kinds": kinds, "parts": {"whole": notes}}}
    assert readme.failures(results).split("\n")[2:] == ["| the search missed it | 1 |", "| the table was misread | 1 |"]
    del notes["q3"]
    with pytest.raises(AssertionError, match="q3"):
        readme.failures(results)


def test_pair():
    def rows(right: str) -> dict:
        return {"rows": [{"id": i, "outcome": "right" if i in right else "wrong"} for i in "abcdefgh"]}

    results = {"one": rows("abcdefg"), "other": rows("gh")}
    assert readme.render("{{pair:one:other}}", results) == "6 against 1 questions, p = 0.12"
    assert readme.render("{{pair:one:one}}", results) == "0 against 0 questions, p = 1.00"

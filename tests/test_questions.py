"""The counting itself, without the downloaded questions."""

import json

import run
from common import EVALS, Question, gold, is_right, outcome
from conftest import REPORT


def question(text: str, answer: str) -> Question:
    return Question("q", text, REPORT, *gold(text, answer))


def test_one_percent_or_the_rounding_that_was_asked_for():
    capex = question("How much, in USD millions?", "$1577.00")
    assert is_right(capex, 1577e6) and is_right(capex, 1590e6) and not is_right(capex, 1600e6)
    ratio = question("Round your answer to two decimal places.", "0.01")
    assert is_right(ratio, 0.0142) and not is_right(ratio, 0.016)
    margin = question("Answer in units of percents and round to one decimal place.", "0.2%")
    assert is_right(margin, 0.0024) and not is_right(margin, 0.2)
    dividends = question("How much (in USD billions)?", "$0.40")
    assert is_right(dividends, 389e6) and not is_right(dividends, 340e6)


def test_outcomes():
    asked = question("How much, in USD millions?", "-1561")
    assert [outcome(asked, True, -1561e6), outcome(asked, True, 1561e6), outcome(asked, False, None)] == [
        "right",
        "wrong",
        "not found",
    ]
    nothing = Question("q", "?", REPORT)
    assert outcome(nothing, True, 5.0) == "invented" and outcome(nothing, False, None) == "refused"


def test_all_published_questions_of_the_type_are_chosen_and_none_is_used_for_trying():
    chosen = json.loads((EVALS / "selection.json").read_text())["ids"]
    assert len(chosen) == len(set(chosen)) == 50
    dev = [json.loads(line) for line in (EVALS / "dev.jsonl").read_text("utf-8").splitlines()]
    none = [json.loads(line) for line in (EVALS / "unanswerable.jsonl").read_text("utf-8").splitlines()]
    assert not {q["report"] for q in dev} & {q["report"] for q in none}
    assert all(q["answer"] is None for q in none) and len(none) == 15


def test_slices_are_joined_and_counted_anew(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    monkeypatch.setattr(run, "load", lambda name: [Question("q1", "?", REPORT), Question("q2", "?", REPORT)])
    row = {"on_page": [True], "evidence_read": True, "tokens_in": 10, "seconds": 1.0}
    run.save("test", "whole.1of2", {"rows": [{"id": "q2", "outcome": "right", "unchecked": "right"} | row]})
    run.save("test", "whole.2of2", {"rows": [{"id": "q1", "outcome": "not found", "unchecked": "wrong"} | row]})
    run.join("test")
    joined = json.loads((tmp_path / "test_whole.json").read_text())
    assert [r["id"] for r in joined["rows"]] == ["q1", "q2"] and len(list(tmp_path.iterdir())) == 1
    assert (joined["summary"]["right"], joined["summary"]["not_found"], joined["unchecked"]["wrong"]) == (1, 1, 1)

"""Measure. Every part writes evals/results/<set>_<part>.json; parts can run on different machines.

uv run python evals/run.py all                  everything below, one after the other
uv run python evals/run.py plan                 what has to be looked up, and the formula: the same for all methods
uv run python evals/run.py plain                one way of parsing: plain | layout | cut | whole
uv run python evals/run.py direct_plain         the model also calculates: direct_plain | direct_whole
uv run python evals/run.py wrong_report         control: every question gets the report of another company
uv run python evals/run.py shuffled             control: passages picked at random from the right report
uv run python evals/run.py search               pages found, without any language model

A part can be measured in slices on several machines: `whole --slice 1/3`, and so on, then `join`.
"""

import argparse
import json
import random
import time
from datetime import date

from common import RESULTS, Question, load, outcome, search_summary, summary

from finreport import calc, config
from finreport.answer import Answer, NotFound, Reader, conclude, digits, queries
from finreport.fetch import Report
from finreport.index import Index
from finreport.models import ModelError, connect
from finreport.parse import METHODS, pages, pieces, size


def save(name: str, part: str, body: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    head = {"set": name, "part": part, "date": date.today().isoformat(), "model": config.LLM_MODEL}
    (RESULTS / f"{name}_{part}.json").write_text(json.dumps(head | body, indent=1, ensure_ascii=False) + "\n", "utf-8")


def make_plans(name: str, questions: list[Question]) -> None:
    reader, plans = Reader(connect(), index=None), {}
    for question in questions:
        used, started = Answer(False), time.perf_counter()
        try:
            plans[question.id] = reader.plan(question.text, used)
        except ModelError as error:
            plans[question.id] = {"company": "", "items": [], "formula": "", "unit": "ratio", "decimals": 2}
            print(question.id, error)
        plans[question.id] |= {"tokens_in": used.tokens_in, "tokens_out": used.tokens_out}
        plans[question.id]["seconds"] = round(time.perf_counter() - started, 1)
        print(question.id, plans[question.id], flush=True)
        save(name, "plan", {"plans": plans})


def on_page(answer: dict, parser: str = "pypdf") -> list[bool]:
    """Is each number of the answer printed on the page it names? Asked of another parser than the one that was read."""
    return [
        digits(v["printed"]) in {digits(n) for n in calc.NUMBER.findall(pages(v["report"], parser)[v["page"] - 1])}
        or not digits(v["printed"])
        for v in answer["values"].values()
    ]


def others(questions: list[Question]) -> list[Report]:
    """For every question a report of another company, always the same one."""
    known = list(dict.fromkeys(q.report for q in questions))
    result = []
    for n, question in enumerate(questions):
        candidates = known[n % len(known) :] + known
        result.append(next(r for r in candidates if r.company != question.report.company))
    return result


def answer_all(name: str, part: str, questions: list[Question], given: list[Report], plans: dict, end: str) -> None:
    direct = part.startswith("direct_")
    method = part.removeprefix("direct_") if part.removeprefix("direct_") in METHODS else "whole"
    reader = Reader(connect(), Index(method))
    rows = []
    for question, report in zip(questions, given, strict=True):
        plan = plans[question.id]
        if part == "wrong_report" and question.gold is None:
            continue
        found = (
            at_random(report, method, question.id)
            if part == "shuffled"
            else reader.collect(question.text, report, plan)
        )
        started = time.perf_counter()
        ask = reader.direct if direct else reader.ask
        answer = ask(question.text, report, plan, found)
        record = answer.record()
        right_report = part != "wrong_report"
        row = {
            "id": question.id,
            "report": report.name,
            "outcome": outcome(question, answer.found, answer.amount),
            "gold": question.gold,
            "amount": answer.amount,
            "text": answer.text,
            "reason": answer.reason,
            "values": record["values"],
            "on_page": on_page(record),
            "evidence_read": right_report and set(question.evidence) <= {p.page for p in found},
            "pages": [p.page for p in found],
            "passages": [p.id for p in found],
            "tokens_in": answer.tokens_in,
            "tokens_out": answer.tokens_out,
            "seconds": round(time.perf_counter() - started, 1),
            "read": answer.raw if direct else answer.raw.get("read", []),
        }
        if not direct:  # the same words of the model, without the checks
            bare = Answer(False)
            try:
                conclude(bare, plan, row["read"], found, report, checks=False)
            except NotFound as reason:
                bare.reason = str(reason)
            row["unchecked"] = outcome(question, bare.found, bare.amount)
            row["unchecked_amount"] = bare.amount
        rows.append(row)
        print(
            row["id"],
            row["outcome"],
            row.get("unchecked"),
            row["text"],
            question.gold,
            row["reason"],
            row["seconds"],
            flush=True,
        )
        save(name, part + end, count(rows) | {"rows": rows})
    print(json.dumps(count(rows), indent=1))


def count(rows: list[dict]) -> dict:
    body = {"summary": summary(rows)}
    if "unchecked" in rows[0]:
        body["unchecked"] = {k: v for k, v in summary(rows, "unchecked").items() if "numbers" not in k}
    return body


def at_random(report: Report, method: str, seed: str) -> list:
    everything, chosen, budget = pieces(report, method), [], config.CONTEXT_CHARS
    random.Random(seed).shuffle(everything)
    for piece in everything:
        if size([piece.text]) <= budget:
            chosen.append(piece)
            budget -= size([piece.text])
        if budget < 500:
            break
    return chosen


def search_only(name: str, questions: list[Question], plans: dict, end: str) -> None:
    """How often the pages with the answer are among what the model would get to read."""
    asked = [q for q in questions if q.evidence]
    rows, parsing = [{"id": q.id, "found": {m: {} for m in METHODS}} for q in asked], {}
    for method, parser in METHODS.items():
        index = Index(method)
        for question, row in zip(asked, rows, strict=True):
            index.add(question.report)
            for by in ("words", "meaning", "both"):
                index.by = by
                found = index.gather(question.report.name, [question.text, *queries(plans[question.id])])
                row["found"][method][by] = set(question.evidence) <= {p.page for p in found}
        for report in {q.report.name for q in asked}:
            kept = json.loads((config.CACHE / "pages" / parser / f"{report}.json").read_text("utf-8"))
            empty = sum(not page.strip() for page in kept["pages"])
            parsing.setdefault(parser, {})[report] = {
                "pages": len(kept["pages"]),
                "seconds": kept["seconds"],
                "without_text": empty,
            }
        print(method, flush=True)
    save(name, "search" + end, {"summary": search_summary(rows, parsing), "rows": rows, "parsing": parsing})


def join(name: str) -> None:
    """Put the slices of every part together again and count anew."""
    slices: dict[str, list[dict]] = {}
    for path in sorted(RESULTS.glob(f"{name}_*.*of*.json")):
        slices.setdefault(path.name.split(".")[0], []).append(json.loads(path.read_text("utf-8")))
        path.unlink()
    order = [q.id for q in load(name)]
    for part, bodies in slices.items():
        rows = sorted((row for body in bodies for row in body["rows"]), key=lambda row: order.index(row["id"]))
        assert len(rows) == len({row["id"] for row in rows}), f"{part}: a question was measured twice"
        config.LLM_MODEL = bodies[0]["model"]
        if part.endswith("_search"):
            parsing = {
                p: {k: v for body in bodies for k, v in body["parsing"][p].items()} for p in bodies[0]["parsing"]
            }
            body = {"summary": search_summary(rows, parsing), "rows": rows, "parsing": parsing}
        else:
            body = count(rows) | {"rows": rows}
        save(name, part.removeprefix(f"{name}_"), body)
        print(part, len(rows), json.dumps(body["summary"]))


def measure(part: str, name: str, first: int | None = None, piece: str | None = None) -> None:
    questions = load(name)[:first]
    if part == "plan":
        return make_plans(name, questions)
    plans = json.loads((RESULTS / f"{name}_plan.json").read_text("utf-8"))["plans"]
    given, end = others(questions) if part == "wrong_report" else [q.report for q in questions], ""
    if piece:  # questions about the same report stay together, so that it is parsed only once
        n, of = map(int, piece.split("/"))
        pairs = sorted(zip(questions, given, strict=True), key=lambda pair: pair[1].name)
        pairs = pairs[len(pairs) * (n - 1) // of : len(pairs) * n // of]
        questions, given, end = [q for q, _ in pairs], [r for _, r in pairs], f".{n}of{of}"
    if part == "search":
        return search_only(name, questions, plans, end)
    answer_all(name, part, questions, given, plans, end)


PARTS = ["plan", *METHODS, "direct_plain", "direct_whole", "wrong_report", "shuffled", "search"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("part", choices=[*PARTS, "all", "join"])
    parser.add_argument("--set", default="test", choices=["test", "dev"])
    parser.add_argument("--first", type=int, help="only the first n questions")
    parser.add_argument("--slice", help="for example 1/3: the first third of the questions")
    options = parser.parse_args()
    if options.part == "join":
        return join(options.set)
    for part in PARTS if options.part == "all" else [options.part]:
        measure(part, options.set, options.first, options.slice)


if __name__ == "__main__":
    main()

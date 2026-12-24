"""Measure. Every part writes evals/results/<set>_<part>.json; parts can run on different machines.

uv run python evals/run.py plan                 what has to be looked up, and the formula: the same for all methods
uv run python evals/run.py plain                one way of parsing: plain | layout | cut | whole
uv run python evals/run.py direct_plain         the model also calculates: direct_plain | direct_whole
uv run python evals/run.py wrong_report         control: every question gets the report of another company
uv run python evals/run.py shuffled             control: passages picked at random from the right report
uv run python evals/run.py search               pages found, without any language model
"""

import argparse
import json
import random
import time
from datetime import date

from common import RESULTS, Question, load, outcome, summary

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


def answer_all(name: str, part: str, questions: list[Question], plans: dict) -> None:
    direct = part.startswith("direct_")
    method = part.removeprefix("direct_") if part.removeprefix("direct_") in METHODS else "whole"
    reader = Reader(connect(), Index(method))
    given = others(questions) if part == "wrong_report" else [q.report for q in questions]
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
        body = {"summary": summary(rows)}
        if not direct:
            body["unchecked"] = {k: v for k, v in summary(rows, "unchecked").items() if "numbers" not in k}
        save(name, part, body | {"rows": rows})
    print(json.dumps(body, indent=1))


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


def search_only(name: str, questions: list[Question], plans: dict) -> None:
    """How often the pages with the answer are among what the model would get to read."""
    asked, table, seconds = [q for q in questions if q.evidence], {}, {}
    for method, parser in METHODS.items():
        index, table[method] = Index(method), {}
        for by in ("words", "meaning", "both"):
            index.by = by
            hits = 0
            for question in asked:
                index.add(question.report)
                found = index.gather(question.report.name, [question.text, *queries(plans[question.id])])
                hits += set(question.evidence) <= {p.page for p in found}
            table[method][by] = hits
        spent = [
            json.loads((config.CACHE / "pages" / parser / f"{r}.json").read_text("utf-8"))
            for r in {q.report.name for q in asked}
        ]
        seconds[parser] = {
            "pages": sum(len(s["pages"]) for s in spent),
            "seconds_per_page": round(sum(s["seconds"] for s in spent) / sum(len(s["pages"]) for s in spent), 3),
            "pages_without_text": sum(not page.strip() for s in spent for page in s["pages"]),
        }
        print(method, table[method], seconds[parser], flush=True)
    save(name, "search", {"asked": len(asked), "all_evidence_pages_found": table, "parsing": seconds})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("part")
    parser.add_argument("--set", default="test", choices=["test", "dev"])
    parser.add_argument("--first", type=int, help="only the first n questions")
    options = parser.parse_args()
    questions = load(options.set)[: options.first]
    if options.part == "plan":
        return make_plans(options.set, questions)
    plans = json.loads((RESULTS / f"{options.set}_plan.json").read_text("utf-8"))["plans"]
    if options.part == "search":
        return search_only(options.set, questions, plans)
    answer_all(options.set, options.part, questions, plans)


if __name__ == "__main__":
    main()

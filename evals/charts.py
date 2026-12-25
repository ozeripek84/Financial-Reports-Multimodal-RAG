"""Questions whose answer is only in a chart: evals/charts.py --set test --slice 1/8

A model that can see describes every page with a picture. Then the same questions are asked four times: with plain text;
with whole tables; with the descriptions added; and, as a control, with the picture of another page in the place of the
one that holds the answer. Each time two programs answer: the one that calculates in Python and the simplest one.
"""

import argparse
import json
import time

from common import EVALS, RESULTS, Question, gold, outcome

from finreport import config
from finreport.answer import Answer, Reader
from finreport.fetch import lines, pdf, reports
from finreport.figures import TASK, with_pictures
from finreport.index import Index
from finreport.models import ModelError, connect

WAYS = {"plain": "plain", "whole": "whole", "described": "whole", "wrong picture": "whole"}


def load(name: str) -> list[Question]:
    return [
        Question(q["id"], q["question"], reports()[q["report"]], *gold(q["question"], q["answer"]), tuple(q["pages"]))
        for q in lines(EVALS / ("charts.jsonl" if name == "test" else "charts_dev.jsonl"))
    ]


def describe(model, name: str) -> list[dict]:
    """What the model sees on every page with a picture of this report."""
    seen = []
    for page, picture in with_pictures(pdf(name)):
        started = time.perf_counter()
        try:
            text = model.describe(picture, TASK)
        except ModelError as error:
            text = "NOTHING"
            print(name, page, error, flush=True)
        seen.append({"page": page, "text": text, "seconds": round(time.perf_counter() - started, 1)})
        print(name, page, seen[-1]["seconds"], text[:150].replace("\n", " "), flush=True)
    return seen


def swapped(seen: list[dict], answers: set[int]) -> list[str]:
    """The same descriptions, but the pages with the answers get that of a page without one."""
    others = [s["text"] for s in seen if s["page"] not in answers]
    assert others, "this report has no other picture"
    return [others[n % len(others)] if s["page"] in answers else s["text"] for n, s in enumerate(seen)]


def join(name: str) -> None:
    paths = list(RESULTS.glob(f"{name}_charts.*of*.json"))
    parts = [json.loads(path.read_text("utf-8")) for path in paths]
    assert len(paths) == int(paths[0].stem.rpartition("of")[2]), "a slice is missing"
    assert len({part["model"] for part in parts}) == 1, "the slices were measured with different models"
    described = {report: seen for part in parts for report, seen in part["described"].items()}
    rows = sorted((r for part in parts for r in part["rows"]), key=lambda r: (r["id"], list(WAYS).index(r["way"])))
    body = {"model": parts[0]["model"], "described": dict(sorted(described.items())), "rows": rows}
    (RESULTS / f"{name}_charts.json").write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", "utf-8")
    for path in paths:
        path.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--set", default="test", choices=("test", "dev"))
    parser.add_argument("--slice", default="1/1", help="for example 2/8: the second eighth of the reports")
    parser.add_argument("--join", action="store_true", help="make one file of the slices")
    options = parser.parse_args()
    if options.join:
        return join(options.set)
    n, of = map(int, options.slice.split("/"))
    asked, model = load(options.set), connect()
    names = sorted({q.report.name for q in asked})[n - 1 :: of]
    body = {"model": config.LLM_MODEL, "described": {}, "rows": []}
    out = RESULTS / (f"{options.set}_charts" + (f".{n}of{of}" if of > 1 else "") + ".json")
    for name in names:
        questions = [q for q in asked if q.report.name == name]
        report, seen = questions[0].report, describe(model, name)
        body["described"][name] = seen
        texts = {
            "described": [s["text"] for s in seen],
            "wrong picture": swapped(seen, {page for q in questions for page in q.evidence}),
        }
        plans = {q.id: Reader(model, None).plan(q.text, Answer(False)) for q in questions}
        for way, method in WAYS.items():
            said = iter(texts.get(way, []))
            eye = (lambda picture, task, said=said: next(said)) if way in texts else None
            reader = Reader(model, Index(method, config.CACHE / "charts" / way.replace(" ", "_"), eye))
            for q in questions:
                found = reader.collect(q.text, report, plans[q.id])
                row = {"id": q.id, "way": way, "expected": q.gold}
                row["reached"] = any(p.kind == "figure" and p.page in q.evidence for p in found)
                for program, ask in (("python", reader.ask), ("simple", reader.direct)):
                    started = time.perf_counter()
                    answer = ask(q.text, report, plans[q.id], found)
                    row[program] = {
                        "outcome": outcome(q, answer.found, answer.amount),
                        "amount": answer.amount,
                        "reason": answer.reason,
                        "seconds": round(time.perf_counter() - started, 1),
                    }
                body["rows"].append(row)
                print(q.id, way, row["reached"], row["python"], row["simple"], flush=True)
                RESULTS.mkdir(exist_ok=True)
                out.write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", "utf-8")


if __name__ == "__main__":
    main()

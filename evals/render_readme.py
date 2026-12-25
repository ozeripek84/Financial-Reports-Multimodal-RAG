"""README.md = README.template.md + numbers from evals/results/*.json and evals/failures.json. None is typed by hand.

{{whole.summary.right}} is replaced by the value at that path, {{table:methods}} by the table a function below makes,
{{pair:whole:plain}} by a comparison of two parts question by question.
`--check` fails when README.md does not match the result files.
"""

import json
import math
import re
import sys
from collections import Counter

from common import EVALS, RESULTS

TEMPLATE, README = EVALS / "README.template.md", EVALS.parent / "README.md"
NAMES = {
    "plain": "plain text (pypdf)",
    "layout": "text that keeps the layout (pdfplumber)",
    "cut": "tables found, then cut like text (pymupdf4llm)",
    "whole": "**tables found and kept whole** (pymupdf4llm)",
}


def percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%"


def table(head: list[str], rows: list[list]) -> str:
    lines = [head, ["---"] + ["---:"] * (len(head) - 1), *rows]
    return "\n".join("| " + " | ".join(map(str, line)) + " |" for line in lines)


def share(summary: dict, key: str) -> str:
    return f"{summary[key]} ({percent(summary[key], summary['answerable'])})"


def counts(summary: dict) -> list:
    return [share(summary, "right"), share(summary, "not_found"), share(summary, "wrong"), summary["invented"]]


HEAD = ["right", '"not found"', "**wrong but confident**", "invented"]


def methods(results: dict) -> str:
    n = results["whole"]["summary"]
    first = f"{n['answerable']} questions with an answer, {n['unanswerable']} without"
    return table([first, *HEAD], [[name, *counts(results[part]["summary"])] for part, name in NAMES.items()])


def steps(results: dict) -> str:
    """What each safeguard is worth, on the same passages."""
    rows = [
        ["the model reads and calculates, plain text", *counts(results["direct_plain"]["summary"])],
        ["the model reads and calculates, whole tables", *counts(results["direct_whole"]["summary"])],
        ["the model reads, Python calculates, no check", *counts(results["whole"]["unchecked"])],
        ["**the model reads, code checks, Python calculates**", *counts(results["whole"]["summary"])],
    ]
    return table(["Same questions, same model", *HEAD], rows)


def controls(results: dict) -> str:
    wrong, mixed = results["wrong_report"], results["shuffled"]
    rows = [
        ["report of another company, no check", *counts(wrong["unchecked"])[:3]],
        ["report of another company", *counts(wrong["summary"])[:3]],
        ["right report, passages picked at random", *counts(mixed["summary"])[:3]],
    ]
    return table([f"{wrong['summary']['answerable']} questions", *HEAD[:3]], rows)


def search(results: dict) -> str:
    found, asked = results["search"]["summary"]["all_evidence_pages_found"], results["search"]["summary"]["asked"]
    rows = [[NAMES[m].replace("*", ""), *(percent(ways[by], asked) for by in ways)] for m, ways in found.items()]
    return table(["All pages with the answer were found", *(f"by {by}" for by in found["whole"])], rows)


def parsing(results: dict) -> str:
    speed = results["search"]["summary"]["parsing"]
    rows = [[name, s["pages"], f"{s['seconds_per_page']:.2f} s", "$0"] for name, s in speed.items()]
    return table(["Parser", "pages", "time per page", "cost per page"], rows)


def failures(results: dict) -> str:
    kinds, judged = results["failures"]["kinds"], results["failures"]["parts"]
    for part, notes in judged.items():
        failed = {r["id"] for r in results[part]["rows"] if r["outcome"] in ("wrong", "not found", "invented")}
        assert set(notes) == failed, f"failures.json does not fit {part}: {set(notes) ^ failed}"
    counted = {part: Counter(note["kind"] for note in notes.values()) for part, notes in judged.items()}
    rows = [[text, *(counted[part][kind] for part in judged)] for kind, text in kinds.items()]
    return table(["What went wrong", *(NAMES[part].replace("*", "") for part in judged)], rows)


SEEN = {
    "plain": "charts off, plain text",
    "whole": "charts off, whole tables",
    "described": "**charts described by the model that sees**",
    "wrong picture": "the same, but with the picture of another page",
}


def charts(results: dict) -> str:
    rows, lines = results["charts"]["rows"], []
    for way, name in SEEN.items():
        mine = [r for r in rows if r["way"] == way]
        counted = [Counter(r[program]["outcome"] for r in mine) for program in ("python", "simple")]
        cells = [c[outcome] for c in counted for outcome in ("right", "not found", "wrong")]
        lines.append([name, *cells])
    head = [f"{len(mine)} questions about charts", *("right", '"not found"', "wrong")]
    return table([*head, "simplest program: right", '"not found"', "wrong"], lines)


def seen(results: dict) -> dict:
    """How well the model sees, apart from searching and answering: is the expected number in its description?"""
    pages = [page for described in results["charts"]["described"].values() for page in described]
    asked = {q["id"]: q for q in map(json.loads, (EVALS / "charts.jsonl").read_text("utf-8").splitlines())}
    texts = {(name, s["page"]): s["text"] for name, all_ in results["charts"]["described"].items() for s in all_}
    said = [
        any(
            re.search(rf"(?<![\d.,]){re.escape(q['answer'])}(?![\d])", texts.get((q["report"], n), ""))
            for n in q["pages"]
        )
        for q in asked.values()
    ]
    reached = [r["reached"] for r in results["charts"]["rows"] if r["way"] == "described"]
    return {
        "pages": len(pages),
        "seconds": f"{sum(p['seconds'] for p in pages) / len(pages):.0f}",
        "with": sum(p["text"].strip().strip(".") != "NOTHING" for p in pages),
        "said": sum(said),
        "asked": len(said),
        "reached": sum(reached),
        "reports": len(results["charts"]["described"]),
    }


def pair(results: dict, one: str, other: str) -> str:
    """How many questions only one of two parts got right, and how likely that is by luck (exact sign test)."""
    if one in SEEN and other == "charts off":
        rows = [r for r in results["charts"]["rows"] if r["simple"]["outcome"] == "right"]
        right = [{r["id"] for r in rows if r["way"] == way} for way in (one, "whole")]
    else:
        right = [{r["id"] for r in results[part]["rows"] if r["outcome"] == "right"} for part in (one, other)]
    a, b = len(right[0] - right[1]), len(right[1] - right[0])
    luck = min(1.0, 2 * sum(math.comb(a + b, k) for k in range(min(a, b) + 1)) / 2 ** (a + b))
    return f"{a} against {b} questions, p = {luck:.3f}" if luck < 0.01 else f"{a} against {b} questions, p = {luck:.2f}"


TABLES = {f.__name__: f for f in (methods, steps, controls, search, parsing, failures, charts)}


def render(template: str, results: dict) -> str:
    def value(match: re.Match) -> str:
        if match[1].startswith("table:"):
            return TABLES[match[1].removeprefix("table:")](results)
        if match[1].startswith("pair:"):
            return pair(results, *match[1].split(":")[1:])
        found = results
        for key in match[1].split("."):
            found = found[key]
        return str(found)

    return re.sub(r"\{\{(.+?)\}\}", value, template)


def main() -> None:
    results = {p.stem.removeprefix("test_"): json.loads(p.read_text("utf-8")) for p in RESULTS.glob("test_*.json")}
    results["failures"] = json.loads((EVALS / "failures.json").read_text("utf-8"))
    if "charts" in results:
        results["seen"] = seen(results)
    text = render(TEMPLATE.read_text("utf-8"), results)
    if "--check" not in sys.argv:
        README.write_text(text, "utf-8")
    elif README.read_text("utf-8") != text:
        sys.exit("README.md does not match the results: run `uv run python evals/render_readme.py`")


if __name__ == "__main__":
    main()

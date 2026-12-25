"""finreport ask "What was the operating margin of Corning in fiscal 2022?" """

import argparse
import sys

from . import config
from .answer import Answer, Reader, same_company
from .fetch import Report, reports
from .index import Index
from .models import ModelError, connect


def choose(company: str, years: list[int]) -> Report | None:
    """The first annual report that covers all years asked for: a report shows its own year and up to two before."""
    known = [r for r in reports().values() if same_company(company, r.company)]
    covering = [r for r in known if max(years) <= r.year <= min(years) + 2]
    return min(covering, key=lambda r: r.year, default=None)


def show(answer: Answer) -> str:
    if not answer.found:
        return f"{answer.text} ({answer.reason})"
    lines = [answer.text, ""]
    for name, value in answer.values.items():
        unit = "" if value.scale in ("ones", "percent") else f" {value.scale}"
        origin = ", read from a chart by a model" if value.kind == "figure" else ""
        lines.append(f"  {name} = {value.printed}{unit}   {value.item}, fiscal year {value.year}")
        lines.append(f"      {value.report}, page {value.page}, row “{value.row}”{origin}")
    return "\n".join([*lines, "", f"  {answer.formula}"])


def main() -> None:
    parser = argparse.ArgumentParser(prog="finreport", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("reports", help="list the reports that can be asked")
    ask = commands.add_parser("ask", help="answer one question about an annual report")
    ask.add_argument("question")
    ask.add_argument("--report", help="name from `finreport reports`; found from the question if left out")
    options = parser.parse_args()

    if options.command == "reports":
        for report in reports().values():
            print(f"{report.name:36}{report.title}")
        return
    try:
        model = connect()
        reader = Reader(model, Index(describe=model.describe if config.FIGURES else None))
        plan = reader.plan(options.question, Answer(False))
        years = [item["fiscal_year"] for item in plan["items"]]
        report = reports().get(options.report) if options.report else choose(plan["company"], years or [0])
        if not report:
            sys.exit(f"Not found: no report of {plan['company']} for these years. See `finreport reports`.")
        print(show(reader.ask(options.question, report, plan)))
    except ModelError as error:
        sys.exit(f"The language model did not answer: {error}")

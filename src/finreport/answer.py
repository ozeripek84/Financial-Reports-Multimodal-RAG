"""From a question to a number that shows where it comes from.

    plan    the model says which line items of which years are needed, and the formula
    search  the pieces of the report for these items
    read    the model finds each item in the pieces and copies what is printed there
    check   code looks up the cell again: the row the model named, the column of the year that was asked for
    calculate   Python does the arithmetic

If one item is missing, the answer is "not found", and it says what is missing.
"""

import re
from dataclasses import asdict, dataclass, field

from . import calc
from .fetch import Report
from .index import Index
from .models import ModelError
from .parse import Piece

PLAN = """You prepare a calculation for a question about a company's annual report. You do not know any amounts.
List each line item that has to be looked up, once per fiscal year, with the name it usually has in the financial
statements and the statement it is in. Give each one a short id (a, b, c, ...).
Then write the formula with these ids, using only + - * / ** and brackets.
- If the question asks for one amount that is printed in the report, use one item and a formula with only its id.
- If the question defines a term, follow its definition exactly. Take the names of the items from it word for word, and
  keep a name together when it contains "and".
- Averages, ratios and margins are not printed in the report. List the amounts they are made of.
- An average between two years needs the item of both years: (a + b) / 2.
- An average of a ratio over three years is the average of the three ratios: (a / b + c / d + e / f) / 3.
- A change in percent from one year to the next is b / a - 1. A margin in percent is a / b.
- A yearly growth rate (CAGR) over n years is (b / a) ** (1 / n) - 1.
- Amounts keep their sign: a loss is already a negative number.
- Never multiply by 100 and never convert units: that is done later.
unit is the unit the answer is asked in; decimals is the number of decimals it is asked in."""

PLAN_FORM = {
    "type": "object",
    "properties": {
        "company": {"type": "string"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "fiscal_year": {"type": "integer"},
                    "statement": {
                        "type": "string",
                        "enum": ["income statement", "balance sheet", "cash flow statement", "other"],
                    },
                },
                "required": ["id", "name", "fiscal_year", "statement"],
                "additionalProperties": False,
            },
        },
        "formula": {"type": "string"},
        "unit": {"type": "string", "enum": list(calc.UNITS)},
        "decimals": {"type": "integer"},
    },
    "required": ["company", "items", "formula", "unit", "decimals"],
    "additionalProperties": False,
}

READ = """You look up amounts in passages of an annual report. You never calculate and never estimate.
For each item find the row and the column of its fiscal year, and copy:
- row: the name of the row, exactly as printed
- column: the heading of the column
- printed: the amount exactly as printed, with commas, brackets and sign
- scale: whether the passage states its amounts in ones, thousands, millions or billions
- passage: the number of the passage
Set found to false if the passages do not state the amount for that company and that year. A similar item, another
year or another company does not count."""

VALUE_FORM = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "row": {"type": "string"},
        "column": {"type": "string"},
        "printed": {"type": "string"},
        "scale": {"type": "string", "enum": list(calc.SCALES)},
        "passage": {"type": "integer"},
    },
    "required": ["found", "row", "column", "printed", "scale", "passage"],
    "additionalProperties": False,
}


def read_form(ids: list[str]) -> dict:
    """One entry for every item. In a free list a small model repeats itself, or forgets an item."""
    return {
        "type": "object",
        "properties": {i: VALUE_FORM for i in ids},
        "required": ids,
        "additionalProperties": False,
    }


DIRECT = """You answer a question about a company's annual report using only the passages you are given.
Work out the answer and give it as one number in the unit the question asks for. In percent, 12.5 means 12.5%.
Set found to false if the passages do not contain what is needed."""

DIRECT_FORM = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "steps": {"type": "string"},
        "answer": {"type": "number"},
        "unit": {"type": "string", "enum": list(calc.UNITS)},
        "passage": {"type": "integer"},
    },
    "required": ["found", "steps", "answer", "unit", "passage"],
    "additionalProperties": False,
}


@dataclass
class Value:
    item: str
    year: int
    printed: str
    scale: str
    amount: float
    report: str
    page: int
    row: str
    kind: str  # text | table | figure: read from a picture, by a model


@dataclass
class Answer:
    found: bool
    text: str = "Not found in the report."
    reason: str = ""  # why there is no answer
    amount: float | None = None  # in ones; percent as a fraction
    formula: str = ""
    values: dict[str, Value] = field(default_factory=dict)
    passages: list[dict] = field(default_factory=list)  # report and page of what the model got to read
    tokens_in: int = 0
    tokens_out: int = 0
    raw: dict = field(default_factory=dict)  # what the model wrote, for the evaluation

    def record(self) -> dict:
        return asdict(self)


class Reader:
    def __init__(self, model, index: Index, checks: bool = True) -> None:
        self.model, self.index, self.checks = model, index, checks

    def ask(self, question: str, report: Report, plan: dict | None = None, pieces: list[Piece] | None = None) -> Answer:
        """`plan` and `pieces` can be given by the evaluation, to compare methods on equal terms."""
        answer = Answer(False)
        try:
            if plan is None:
                plan = self.plan(question, answer)
            if not plan["items"]:
                raise NotFound("the model named nothing to look up")
            pieces = pieces if pieces is not None else self.collect(question, report, plan)
            answer.passages = [{"report": p.report, "page": p.page, "kind": p.kind} for p in pieces]
            read = self.read(plan, pieces, report, answer)
            answer.raw = {"plan": plan, "read": read}
            return conclude(answer, plan, read, pieces, report, self.checks)
        except NotFound as reason:
            answer.reason = str(reason)
        except ModelError as error:
            answer.reason = f"model: {error}"
        return answer

    def plan(self, question: str, answer: Answer) -> dict:
        return settle(self.call(PLAN, f"Question: {question}", PLAN_FORM, answer))

    def collect(self, question: str, report: Report, plan: dict) -> list[Piece]:
        self.index.add(report)
        return self.index.gather(report.name, [question, *(queries(plan))])

    def read(self, plan: dict, pieces: list[Piece], report: Report, answer: Answer) -> list[dict]:
        items = "\n".join(
            f"- id {i['id']}: {i['name']}, fiscal year {i['fiscal_year']} ({i['statement']})" for i in plan["items"]
        )
        user = f"{passages(pieces, report)}\n\nItems to look up, all for {plan['company']}:\n{items}"
        ids = list(dict.fromkeys(i["id"] for i in plan["items"]))
        said = self.call(READ, user, read_form(ids), answer)
        return [{"id": i, **said[i]} for i in ids]

    def direct(self, question: str, report: Report, plan: dict, pieces: list[Piece] | None = None) -> Answer:
        """The usual way, for comparison: the model reads and calculates in one go."""
        answer = Answer(False)
        pieces = pieces if pieces is not None else self.collect(question, report, plan)
        answer.passages = [{"report": p.report, "page": p.page, "kind": p.kind} for p in pieces]
        try:
            said = self.call(DIRECT, f"{passages(pieces, report)}\n\nQuestion: {question}", DIRECT_FORM, answer)
        except ModelError as error:
            answer.reason = f"model: {error}"
            return answer
        answer.raw = said
        if said["found"]:
            answer.found, answer.amount = True, said["answer"] * calc.UNITS[said["unit"]]
            answer.text = calc.show(answer.amount, said["unit"], 2)
        return answer

    def call(self, system: str, user: str, form: dict, answer: Answer) -> dict:
        said, tokens_in, tokens_out = self.model.ask(system, user, form)
        answer.tokens_in += tokens_in
        answer.tokens_out += tokens_out
        return said


class NotFound(Exception):
    pass


def settle(plan: dict) -> dict:
    """Put right what a small model often gets wrong in a plan, without knowing the question."""
    items, formula = [], plan["formula"]
    for item in plan["items"]:
        if not re.search(rf"\b{re.escape(item['id'])}\b", formula):
            continue  # looked up for nothing, and one more way to end in "not found"
        years = sorted({int(year) for year in re.findall(r"\b20\d\d\b", item["name"].replace("FY", " "))})
        name = re.sub(
            r"\s*(?:\b(?:between|from|for|in|of)\s+)?\b(?:FY ?)?20\d\d\b(?: and| to| -)?", "", item["name"]
        ).strip()
        if average := re.match(r"average (?!.*\bper\b)", name, re.I):  # no statement prints an average of two years
            first, last = (years[0], years[-1]) if len(years) > 1 else (item["fiscal_year"] - 1, item["fiscal_year"])
            pair = [
                item | {"id": f"{item['id']}_{y}", "name": name[average.end() :], "fiscal_year": y}
                for y in (first, last)
            ]
            items += pair
            formula = re.sub(rf"\b{re.escape(item['id'])}\b", f"(({pair[0]['id']} + {pair[1]['id']}) / 2)", formula)
        else:
            items.append(item | {"name": name or item["name"]})
    return plan | {"items": items, "formula": formula}


def queries(plan: dict) -> list[str]:
    return [f"{item['name']} {item['statement'].replace('other', '')}".strip() for item in plan["items"]]


def passages(pieces: list[Piece], report: Report) -> str:
    return "\n\n".join(f"[Passage {n}] {report.title}, page {p.page}\n{p.text}" for n, p in enumerate(pieces, 1))


def conclude(answer: Answer, plan: dict, read: list[dict], pieces: list[Piece], report: Report, checks: bool) -> Answer:
    """What the model read becomes an answer, or not. No model is involved from here on."""
    if checks and not same_company(plan["company"], report.company):
        raise NotFound(f"the question is about {plan['company']}, the report is from {report.company}")
    said = {value["id"]: value for value in read}
    for item in plan["items"]:
        found = said.get(item["id"])
        name = f"{item['name']} {item['fiscal_year']}"
        if not found or not found["found"] or not 1 <= found["passage"] <= len(pieces):
            raise NotFound(f"missing: {name}")
        piece, printed = pieces[found["passage"] - 1], found["printed"]
        if checks:
            piece, printed = look_up(pieces, piece, found, item)
        number = calc.amount(printed) if printed else None
        if number is None:
            raise NotFound(f"the passage does not print it: {name}")
        unit = "percent" if is_percent(printed, piece) else scale(piece.text, found, checks)
        number = calc.signed(item["name"], number) * (0.01 if unit == "percent" else calc.SCALES[unit])
        answer.values[item["id"]] = Value(
            item["name"], item["fiscal_year"], printed.strip(), unit, number,
            piece.report, piece.page, found["row"], piece.kind,
        )  # fmt: skip
    formula = calc.without_hundred(plan["formula"]) if plan["unit"] == "percent" else plan["formula"]
    try:
        answer.amount = calc.calculate(formula, {k: v.amount for k, v in answer.values.items()})
    except ValueError as error:
        raise NotFound(str(error)) from error
    answer.found, answer.formula = True, formula
    answer.text = calc.show(answer.amount, plan["unit"], min(max(plan["decimals"], 0), 4))
    return answer


def is_percent(printed: str, piece: Piece) -> bool:
    """A share that is printed as such, as in a pie chart. The model often copies the number without the sign."""
    alone = rf"(?<![\d.,]){re.escape(printed.strip())}\s?%"
    return "%" in printed or (piece.kind == "figure" and bool(re.search(alone, piece.text)))


def same_company(asked: str, reported: str) -> bool:
    def core(name: str) -> str:
        name = re.sub(r"\b(the|inc|corp|corporation|company|co|plc|ltd|incorporated|group)\b", "", name.lower())
        return re.sub(r"[^a-z0-9]", "", name)

    a, b = core(asked), core(reported)
    return bool(a and b) and (a in b or b in a)


STATED = re.compile(r"\b(?:in|dollars in) (thousands|millions|billions)\b|\((thousands|millions|billions)\b", re.I)


def scale(text: str, found: dict, checks: bool) -> str:
    """The passage's own statement counts more than what the model says about it."""
    stated = STATED.search(text) if checks else None
    return next(word for word in stated.groups() if word).lower() if stated else found["scale"]


def look_up(pieces: list[Piece], named: Piece, found: dict, item: dict) -> tuple[Piece, str | None]:
    """The amount in the passage the model named. A wrong passage number is repaired if another passage prints the
    same amount in the same row."""
    printed = cell(named.text, found, item["fiscal_year"])
    if printed:
        return named, printed
    for piece in pieces:
        if letters(found["row"]) and letters(found["row"]) in letters(piece.text):
            printed = cell(piece.text, found, item["fiscal_year"])
            if printed and digits(printed) == digits(found["printed"]):
                return piece, printed
    return named, None


def cell(text: str, found: dict, year: int) -> str | None:
    """Look the amount up again, in the row the model named. None if the passage does not print it there.

    In a table with years in its heading, the year decides the column, whatever the model copied.
    """
    wanted = digits(found["printed"])
    rows = [[c.strip() for c in line.split("|")[1:-1]] for line in text.split("\n") if line.startswith("|")]
    rows_with_amounts = [r for r in rows if r and letters(r[0]) and any(calc.amount(c) is not None for c in r[1:])]
    named = [r for r in rows_with_amounts if letters(r[0]) == letters(found["row"])] or [
        r
        for r in rows_with_amounts
        if wanted and wanted in map(digits, r[1:]) and (similar(r[0], found["row"]) or similar(r[0], found["column"]))
    ]
    if named:
        holding = [r for r in named if wanted and wanted in map(digits, r[1:])]
        row = (holding or named)[0]
        column = year_column(rows, year, len(row))
        if column is not None and calc.amount(row[column]) is not None:
            return row[column]
        columns = [n for n, c in enumerate(row) if n and wanted and digits(c) == wanted]
        return row[columns[0]] if columns and not another_year(rows, columns[0], year, len(row)) else None
    if rows and any(digits(c) == wanted for r in rows for c in r[1:]):
        return None  # printed, but in another row than the one the model named
    return found["printed"] if wanted and wanted in {digits(n) for n in calc.NUMBER.findall(text)} else None


def similar(printed: str, said: str) -> bool:
    """The same name but for "Total" and for what is in brackets or after a dash: "Inventories (Note 5)"."""
    a, b = (letters(re.sub(r"^\W*total\b|\(.*?\)|\s[-–—]\s.*", "", name, flags=re.I)) for name in (printed, said))
    return bool(a) and a == b


def year_column(rows: list[list[str]], year: int, width: int) -> int | None:
    for row in rows[:4]:
        columns = [n for n, c in enumerate(row) if n and re.search(rf"\b{year}\b", c)]
        if len(columns) == 1 and len(row) == width:
            return columns[0]
    return None


def another_year(rows: list[list[str]], column: int, year: int, width: int) -> bool:
    """Is the heading of this column a year, but not the one that was asked for?"""
    headings = " ".join(row[column] for row in rows[:4] if len(row) == width)
    return bool(re.search(r"\b20\d\d\b", headings)) and not re.search(rf"\b{year}\b", headings)


def digits(text: str) -> str:
    return re.sub(r"[^\d.]", "", text).strip(".")


def letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())

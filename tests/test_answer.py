import pytest
from conftest import BALANCE, REPORT, FakeModel, plan, value

from finreport.answer import Reader, cell, same_company
from finreport.index import Index
from finreport.parse import Piece

ASSETS, DEBTS = ("a", "Total current assets", 2015), ("b", "Total current liabilities", 2015)
PIECE = Piece("p", REPORT.name, 57, "table", BALANCE)


def ask(the_plan, *values, checks=True, pieces=(PIECE,), report=REPORT):
    model = FakeModel(the_plan, {"values": list(values)})
    return Reader(model, index=None, checks=checks).ask("?", report, pieces=list(pieces))


def test_the_model_reads_and_python_calculates():
    answer = ask(
        plan(ASSETS, DEBTS, formula="a / b"),
        value("a", "Total current assets", "4,821,892"),
        value("b", "Total current liabilities", "2,213,556"),
    )
    assert answer.text == "2.18" and answer.formula == "a / b"
    assert (answer.values["a"].page, answer.values["a"].printed, answer.values["a"].amount) == (
        57,
        "4,821,892",
        4821892e3,
    )
    assert (answer.tokens_in, answer.tokens_out) == (200, 20)


def test_the_year_decides_the_column():
    wrong_year = value("a", "Total current assets", "4,602,328", column="2015")
    assert ask(plan(ASSETS, unit="USD millions", decimals=0), wrong_year).text == "$4,822 millions"
    unchecked = ask(plan(ASSETS, unit="USD millions", decimals=0), wrong_year, checks=False)
    assert unchecked.text == "$4,602 millions"


@pytest.mark.parametrize(
    "read",
    [
        value("a", "Total current assets", "9,999,999", column="2013"),  # printed nowhere, and no column for the year
        value("a", "Total current ratio", "4,821,892"),  # printed, but in another row
        value("a", "Total current assets", "4,821,892", found=False),
        value("a", "Total current assets", "4,821,892", passage=7),
        value("z", "Total current assets", "4,821,892"),
    ],
)
def test_what_cannot_be_confirmed_is_not_an_answer(read):
    answer = ask(plan(("a", "Total current assets", 2013)), read)
    assert not answer.found and answer.amount is None and "Total current assets 2013" in answer.reason


def test_the_unit_comes_from_the_passage_and_not_from_the_model():
    read = value("a", "Total current assets", "4,821,892", scale="millions")
    assert ask(plan(ASSETS, unit="USD billions"), read).text == "$4.82 billions"
    assert ask(plan(ASSETS, unit="USD billions"), read, checks=False).text == "$4,821.89 billions"


def test_report_of_another_company():
    read = value("a", "Total current assets", "4,821,892")
    answer = ask(plan(ASSETS, company="Zenith"), read)
    assert not answer.found and "Zenith" in answer.reason
    assert ask(plan(ASSETS, company="Zenith"), read, checks=False).found


def test_company_names():
    assert same_company("Block (formerly known as Square)", "Block")
    assert same_company("The Coca-Cola Company", "Coca Cola") and same_company("AES", "AES Corporation")
    assert not same_company("Adobe", "Amazon") and not same_company("", "Amazon")


def test_cell_in_plain_text():
    text = "Net sales\n $ 495,761  $ 481,317 Membership and other income\n 4,582"
    assert cell(text, value("a", "Net sales", "$ 495,761"), 2018) == "$ 495,761"
    assert cell(text, value("a", "Net sales", "495,76"), 2018) is None


def test_dash_is_zero_and_brackets_are_minus():
    taxes = ask(plan(("a", "Deferred income taxes", 2015), unit="USD"), value("a", "Deferred income taxes", "—"))
    assert taxes.amount == 0
    loss = ask(plan(("a", "Net income (loss)", 2015), unit="USD millions"), value("a", "Net loss", "(505)"))
    assert loss.text == "-$0.51 millions" or loss.text == "-$0.50 millions"


def test_from_pdf_to_answer(folder):
    model = FakeModel(
        plan(ASSETS, DEBTS, formula="a / b"),
        {
            "values": [
                value("a", "Total current assets", "4,821,892"),
                value("b", "Total current liabilities", "2,213,556"),
            ]
        },
    )
    answer = Reader(model, Index("whole")).ask("What is the working capital ratio of Acme in fiscal 2015?", REPORT)
    assert answer.text == "2.18" and answer.values["b"].page == 2
    assert "Acme, annual report (form 10-K) for fiscal year 2015, page 2" in model.asked[1][1]


def test_the_usual_way_for_comparison(folder):
    model = FakeModel({"found": True, "steps": "", "answer": 12.5, "unit": "percent", "passage": 1})
    answer = Reader(model, index=None).direct("?", REPORT, plan(ASSETS), [PIECE])
    assert answer.found and answer.amount == 0.125 and answer.text == "12.50%"

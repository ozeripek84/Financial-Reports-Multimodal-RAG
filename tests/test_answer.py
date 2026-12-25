import pytest
from conftest import BALANCE, REPORT, FakeModel, plan, read, value

from finreport.answer import Reader, cell, same_company, settle
from finreport.index import Index
from finreport.parse import Piece

ASSETS, DEBTS = ("a", "Total current assets", 2015), ("b", "Total current liabilities", 2015)
PIECE = Piece("p", REPORT.name, 57, "table", BALANCE)


def ask(the_plan, *values, checks=True, pieces=(PIECE,), report=REPORT):
    model = FakeModel(the_plan, read(*values))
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
    "said",
    [
        value("a", "Total current assets", "9,999,999", column="2013"),  # printed nowhere, and no column for the year
        value("a", "Total current ratio", "4,821,892"),  # printed, but in another row
        value("a", "Total current assets", "4,821,892", found=False),
        value("a", "Total current assets", "4,821,892", passage=7),
        value("a", "Total", "4,821,892", column="2013"),
        value("a", "Total current assets", "4,602,328"),  # in the column of 2014
    ],
)
def test_what_cannot_be_confirmed_is_not_an_answer(said):
    answer = ask(plan(("a", "Total current assets", 2013)), said)
    assert not answer.found and answer.amount is None and "Total current assets 2013" in answer.reason


def test_a_wrong_passage_number_is_repaired():
    story = Piece("s", REPORT.name, 3, "text", "Total current assets grew.")
    answer = ask(plan(ASSETS), value("a", "Total current assets", "4,821,892"), pieces=(story, PIECE))
    assert answer.values["a"].page == 57
    assert not ask(plan(ASSETS), value("a", "Total current assets", "4,821"), pieces=(story, PIECE)).found


def test_notes_after_the_name_of_a_row():
    text = "|Taxes on income (Note 8)|3,784|1,898|"
    assert cell(text, value("a", "Taxes on income", "$3,784"), 2015) == "3,784"
    assert cell(text, value("a", "Provision", "3,784", column="Taxes on income"), 2015) == "3,784"
    assert cell(text, value("a", "Taxes on income", "3,999"), 2015) is None
    assert cell("|Total taxes on income|3,784|", value("a", "Taxes on income", "3,784"), 2015) == "3,784"
    assert cell("|Taxes on income, not yet paid|3,784|", value("a", "Taxes on income", "3,784"), 2015) is None


def test_the_unit_comes_from_the_passage_and_not_from_the_model():
    said = value("a", "Total current assets", "4,821,892", scale="millions")
    assert ask(plan(ASSETS, unit="USD billions"), said).text == "$4.82 billions"
    assert ask(plan(ASSETS, unit="USD billions"), said, checks=False).text == "$4,821.89 billions"


def test_a_share_in_a_chart_is_a_percentage():
    pie = Piece("f", REPORT.name, 13, "figure", "Pie chart, sources of water, in millions of gallons\nGroundwater: 27%")
    the_plan = plan(("a", "Share of groundwater", 2015), unit="percent", decimals=0)
    for printed in ("27%", "27"):  # with the sign, or without it
        answer = ask(the_plan, value("a", "Groundwater", printed, scale="millions"), pieces=(pie,))
        assert (answer.text, answer.values["a"].kind, answer.values["a"].page) == ("27%", "figure", 13)
    assert not ask(the_plan, value("a", "Groundwater", "72%"), pieces=(pie,)).found


def test_a_plan_is_put_right():
    average = plan(
        ("a", "Average inventory between FY2021 and FY2022", 2022),
        ("b", "FY2022 Cost of products sold", 2022),
        ("c", "Total assets", 2022),
        formula="365 * a / b",
    )
    settled = settle(average)
    assert settled["formula"] == "365 * ((a_2021 + a_2022) / 2) / b"  # and c is not looked up: nothing needs it
    assert [(i["name"], i["fiscal_year"]) for i in settled["items"]] == [
        ("inventory", 2021),
        ("inventory", 2022),
        ("Cost of products sold", 2022),
    ]
    assert [i["fiscal_year"] for i in settle(plan(("x", "Average total assets", 2019), formula="x"))["items"]] == [
        2018,
        2019,
    ]
    price = plan(("a", "Average price paid per share", 2019))
    assert settle(price) == price


def test_report_of_another_company():
    said = value("a", "Total current assets", "4,821,892")
    answer = ask(plan(ASSETS, company="Zenith"), said)
    assert not answer.found and "Zenith" in answer.reason
    assert ask(plan(ASSETS, company="Zenith"), said, checks=False).found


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
        read(
            value("a", "Total current assets", "4,821,892"),
            value("b", "Total current liabilities", "2,213,556"),
        ),
    )
    answer = Reader(model, Index("whole")).ask("What is the working capital ratio of Acme in fiscal 2015?", REPORT)
    assert answer.text == "2.18" and answer.values["b"].page == 2
    assert "Acme, annual report (form 10-K) for fiscal year 2015, page 2" in model.asked[1][1]


def test_the_usual_way_for_comparison(folder):
    model = FakeModel({"found": True, "steps": "", "answer": 12.5, "unit": "percent", "passage": 1})
    answer = Reader(model, index=None).direct("?", REPORT, plan(ASSETS), [PIECE])
    assert answer.found and answer.amount == 0.125 and answer.text == "12.50%"

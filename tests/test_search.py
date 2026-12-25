from conftest import REPORT

from finreport.fetch import Report
from finreport.index import Index, gist
from finreport.parse import Piece


def test_only_the_report_that_was_asked_for(folder):
    import shutil

    from finreport import config

    other = Report("ZENITH_2015_10K", "Zenith", 2015, "10-K")
    shutil.copy(config.DATA / f"{REPORT.name}.pdf", config.DATA / f"{other.name}.pdf")
    index = Index("whole")
    index.add(REPORT)
    index.add(other)
    index.add(other)  # a second time changes nothing
    found = index.search(REPORT.name, "total current assets")
    assert found and {p.report for p in found} == {REPORT.name}
    assert len(found) == len({p.id for p in found})
    assert index.gather(REPORT.name, ["total current assets"])[0].page == 2


def test_the_reading_budget(folder):
    index = Index("cut")
    index.add(REPORT)
    assert len(index.gather(REPORT.name, ["cash", "anvils"])) >= 2
    assert len(index.gather(REPORT.name, ["cash", "anvils"], limit=10)) == 1  # never nothing


def test_meaning_search_sees_row_names_and_no_amounts():
    table = Piece(
        "p", "r", 1, "table", "Balance sheet\n|Cash||$ 876,560|(1,117)|\n|---|---|---|---|\n|Goodwill||—|5.5%|"
    )
    assert gist(table).split() == ["Balance", "sheet", "Cash", "Goodwill"]


def test_descriptions_of_charts_are_searched(folder):
    seen = []

    def describe(png, task):
        seen.append(png)
        return "Bar chart, sales by year. 2012: about 40, 2013: about 90"

    index = Index("whole", describe=describe)
    index.add(REPORT)
    assert len(seen) == 1 and seen[0].startswith(b"\x89PNG")  # only the page with the chart
    found = index.search(REPORT.name, "bar chart sales by year")
    assert any(p.kind == "figure" and p.page == 3 for p in found)
    always = index.gather(REPORT.name, ["total assets"])  # also for a question whose words are elsewhere
    assert any(p.kind == "figure" for p in always) and any(p.kind != "figure" for p in always)


def test_a_page_without_a_chart_adds_nothing(folder):
    index = Index("whole", describe=lambda png, task: "NOTHING.")
    index.add(REPORT)
    assert all(p.kind != "figure" for p in index.search(REPORT.name, "sales", limit=30))

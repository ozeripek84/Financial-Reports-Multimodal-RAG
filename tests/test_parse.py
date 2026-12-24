from conftest import REPORT

from finreport import config
from finreport.parse import METHODS, blocks, pages, pieces, split, tidy


def test_a_table_stays_whole_and_keeps_its_title(folder):
    table = next(p for p in pieces(REPORT, "whole") if p.kind == "table")
    assert table.page == 2
    for part in ("BALANCE SHEETS", "In thousands", "2015", "Cash", "2,494,435"):
        assert part in table.text


def test_every_method_reads_the_same_amounts(folder):
    for method in METHODS:
        assert any("4,821,892" in p.text and p.page == 2 for p in pieces(REPORT, method)), method


def test_a_long_table_is_cut_only_by_the_cutting_methods(folder, monkeypatch):
    monkeypatch.setattr(config, "PIECE_CHARS", 120)
    monkeypatch.setattr(config, "OVERLAP_CHARS", 30)
    assert sum(p.kind == "table" for p in pieces(REPORT, "whole")) == 1
    assert sum(p.page == 2 for p in pieces(REPORT, "cut")) > 1


def test_pieces_overlap_and_lose_nothing():
    lines = [f"line {n} with some words" for n in range(300)]
    found = list(split(lines))
    assert all(any(line in piece for piece in found) for line in lines)
    assert found[0].split("\n")[-1] in found[1]
    assert max(map(len, found)) <= config.PIECE_CHARS + 30


def test_blocks_separate_text_and_tables():
    lines = ["Story.", "Balance sheet", "|a|b|", "|1|2|", "More story.", "|c|d|"]
    assert [kind for kind, _ in blocks(lines)] == ["text", "table", "text", "table"]
    assert list(blocks(lines))[1][1][:2] == ["Story.", "Balance sheet"]


def test_dots_between_label_and_number_are_dropped():
    assert tidy("Goodwill.................. 5,366,881\n\n**Total**<br>x") == "Goodwill  5,366,881\n Total  x"


def test_parsing_is_done_once(folder, monkeypatch):
    first = pages(REPORT.name, "pypdf")
    monkeypatch.setitem(__import__("finreport.parse").parse.PARSERS, "pypdf", None)
    assert pages(REPORT.name, "pypdf") == first

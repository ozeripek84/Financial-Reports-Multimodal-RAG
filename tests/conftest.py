import json

import numpy as np
import pymupdf
import pytest

from finreport import config, index
from finreport.fetch import Report

BALANCE = """ACME CORPORATION
CONSOLIDATED BALANCE SHEETS
(In thousands, except par value)
|||2015|2014|
|---|---|---|---|
|Total current assets||4,821,892|4,602,328|
|Total current liabilities||2,213,556|2,494,435|
|Net loss||(505)|(951)|
|Deferred income taxes||—|95,279|"""
REPORT = Report("ACME_2015_10K", "Acme", 2015, "10-K")


class FakeSearchModel:
    """Letters as meaning: enough to tell a balance sheet from a story, without a download."""

    def __init__(self, *_, **__):
        pass

    def embed(self, texts, **_):
        for text in texts:
            counts = np.array([text.lower().count(c) for c in "abcdefghijklmnopqrstuvwxyz"], float) + 0.01
            yield np.resize(counts / np.linalg.norm(counts), 384)

    def query_embed(self, text):
        return self.embed([text])


class FakeWords(FakeSearchModel):
    def embed(self, texts, **_):
        for text in texts:
            words = sorted({sum(map(ord, w)) * 31 + len(w) for w in text.lower().split()})
            yield type("Sparse", (), {"as_object": lambda self, w=words: {"indices": w, "values": [1.0] * len(w)}})()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """An empty data and cache folder, with one small report: a page of text, a page with a table, one with a chart."""
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(index, "TextEmbedding", FakeSearchModel)
    monkeypatch.setattr(index, "SparseTextEmbedding", FakeWords)
    config.DATA.mkdir()
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((60, 80), "Acme makes anvils. The company was founded long ago and sells them everywhere.")
    page = document.new_page()
    for n, line in enumerate(["ACME CORPORATION", "CONSOLIDATED BALANCE SHEETS", "(In thousands)"]):
        page.insert_text((200, 60 + 14 * n), line)
    rows = [("", "2015", "2014"), ("Cash", "876,560", "1,117,400"), ("Inventories", "3,111", "2,622")]
    rows += [
        ("Total current assets", "4,821,892", "4,602,328"),
        ("Total current liabilities", "2,213,556", "2,494,435"),
    ]
    for n, row in enumerate(rows):
        for x, text in zip((60, 380, 470), row, strict=True):
            page.insert_text((x, 130 + 16 * n), text)
    page = document.new_page()
    page.insert_text((60, 60), "Sales by year")
    for n, height in enumerate((40, 90, 140, 200)):
        page.draw_rect(pymupdf.Rect(80 + 60 * n, 400 - height, 120 + 60 * n, 400), fill=(0.2, 0.4, 0.8))
    document.save(config.DATA / f"{REPORT.name}.pdf")
    return tmp_path


class FakeModel:
    """Says what the test tells it to say, in turn, and remembers what it was asked."""

    def __init__(self, *said: dict):
        self.said, self.asked = list(said), []

    def ask(self, system: str, user: str, form: dict):
        self.asked.append((system, user))
        said = self.said.pop(0)
        assert set(form["required"]) <= set(json.loads(json.dumps(said)))
        return said, 100, 10


def plan(*items, formula="a", unit="ratio", decimals=2, company="Acme") -> dict:
    items = [{"id": i, "name": name, "fiscal_year": year, "statement": "balance sheet"} for i, name, year in items]
    return {"company": company, "items": items, "formula": formula, "unit": unit, "decimals": decimals}


def read(*values: dict) -> dict:
    """What the model returns: one entry per item."""
    return {v["id"]: {k: x for k, x in v.items() if k != "id"} for v in values}


def value(id, row, printed, column="2015", scale="thousands", passage=1, found=True) -> dict:
    return {
        "id": id,
        "found": found,
        "row": row,
        "column": column,
        "printed": printed,
        "scale": scale,
        "passage": passage,
    }

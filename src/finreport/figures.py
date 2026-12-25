"""Charts and pictures: a model that can see describes the page, and the description is searched like any text.

This way is built and tested against a stand-in provider. It is not measured, see the README.
"""

import io
from collections.abc import Callable, Iterator

from .fetch import Report, pdf
from .parse import Piece

SHARE = 0.08  # of the page that images must cover
TASK = """This is one page of a company's annual report. Describe only its charts, graphs and pictures, not its text
or tables. For a chart give the title, the axes with their units, and every series with the values that can be read,
as "name, period: value". Write "about" before a value that is estimated from the length of a bar or the height of a
line. If the page has no chart or graph with information, answer with the single word NOTHING."""


def with_pictures(path) -> Iterator[tuple[int, bytes]]:
    """Page number and picture of every page with an embedded image of some size.

    A chart that is drawn with lines and boxes is not found, but its numbers are ordinary text of the page.
    """
    import pdfplumber
    import pypdfium2

    with pdfplumber.open(path) as document:
        numbers = [n for n, page in enumerate(document.pages) if has_picture(page)]
    drawing = pypdfium2.PdfDocument(path)
    for number in numbers:
        out = io.BytesIO()
        drawing[number].render(scale=1.5).to_pil().save(out, format="PNG")
        yield number + 1, out.getvalue()
    drawing.close()


def has_picture(page) -> bool:
    images = sum(abs((i["x1"] - i["x0"]) * (i["bottom"] - i["top"])) for i in page.images)
    page.close()
    return images > SHARE * page.width * page.height


def figures(report: Report, describe: Callable[[bytes, str], str]) -> list[Piece]:
    found = []
    for page, picture in with_pictures(pdf(report.name)):
        text = describe(picture, TASK)
        if text.strip().strip(".") != "NOTHING":
            found.append(Piece(f"{report.name}/{page}/figure", report.name, page, "figure", text))
    return found

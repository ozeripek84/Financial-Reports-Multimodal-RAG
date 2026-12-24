import pytest

from finreport import calc


@pytest.mark.parametrize(
    ("printed", "amount"),
    [
        ("$ 1,577", 1577),
        ("(1,577)", -1577),
        ("$ (0.02)", -0.02),
        ("-$12.5", -12.5),
        ("—", 0),
        ("$ —", 0),
        ("8.738", 8.738),
        ("n/a", None),
        ("", None),
    ],
)
def test_amounts_as_printed(printed, amount):
    assert calc.amount(printed) == amount


def test_brackets_are_a_minus_only_where_a_result_can_be_negative():
    assert calc.signed("Net income (loss)", -505) == -505
    assert calc.signed("Purchases of property and equipment", -1577) == 1577
    assert calc.signed("Net cash used in investing activities", -9) == -9


def test_formula():
    assert calc.calculate("365 * ((a + b) / 2) / c", {"a": 10, "b": 20, "c": 365}) == 15
    assert calc.calculate("(b / a) ** (1 / 2) - 1", {"a": 100, "b": 121}) == pytest.approx(0.1)
    assert calc.calculate("-a", {"a": 1}) == -1
    assert calc.calculate("{a} / {b}", {"a": 1, "b": 2}) == 0.5
    assert calc.calculate("pow(b / a, 1 / 2) - 1", {"a": 4, "b": 9}) == 0.5


@pytest.mark.parametrize(
    "formula",
    ["__import__('os')", "a.real", "a if a else 1", "x", "a / 0", "a **", "9 ** 9 ** 9", "[a]", "'a'", "(0-a) ** 0.5"],
)
def test_anything_else_is_refused(formula):
    with pytest.raises(ValueError):
        calc.calculate(formula, {"a": 1.0})


def test_percent_is_a_unit_and_not_a_factor():
    assert calc.without_hundred("(b / a - 1) * 100") == "(b / a - 1)"
    assert calc.without_hundred("100 * a / b") == "a / b"
    assert calc.without_hundred("a * 1000 / b") == "a * 1000 / b"


def test_display():
    assert calc.show(1.577e9, "USD millions", 0) == "$1,577 millions"
    assert calc.show(-1.561e9, "USD millions", 0) == "-$1,561 millions"
    assert calc.show(0.6543, "percent", 1) == "65.4%"
    assert calc.show(93.857, "days", 2) == "93.86 days"

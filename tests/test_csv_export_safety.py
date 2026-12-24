import pytest

from app.main import _safe_csv_cell


@pytest.mark.parametrize("value", [
    "=1+1",
    "+SUM(A1:A2)",
    "-1+2",
    "@HYPERLINK(\"https://example.invalid\",\"open\")",
    "\u00a0=1+1",
    "\u2003+1+1",
    "\v@SUM(A1:A2)",
    "\f-HYPERLINK(\"x\",\"x\")",
])
def test_csv_formula_like_text_is_prefixed_even_after_unicode_or_control_whitespace(value):
    assert _safe_csv_cell(value) == "'" + value


@pytest.mark.parametrize("value", [
    "ordinary text",
    "  ordinary text",
    0,
    -1,
    1.25,
    None,
])
def test_csv_safe_cell_preserves_non_formula_values(value):
    assert _safe_csv_cell(value) == value

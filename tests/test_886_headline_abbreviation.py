"""#886: the conclusion headline is the summary's first sentence; the period
of an abbreviation such as "i.e." is not a sentence end. Display only."""

from __future__ import annotations

import re

import pytest

from opspilot.web.incident_view import opening
from tests.test_workbench_p3_late_results import _incident_html, _report

FIRST = (
    "Checkout fails because the payment flag is on, i.e. every charge "
    "request is rejected (e.g. card and wallet)."
)
REST = "Spans show it."


def _concl(summary: str) -> tuple[str, str]:
    report = _report().model_copy(update={"summary": summary})
    html = _incident_html(report)
    lede = re.search(r'<span class="lede">(.*?)</span>', html, re.S)
    rest = re.search(r'<span class="rest">(.*?)</span>', html, re.S)
    assert lede is not None, "no conclusion headline rendered"
    return lede.group(1), rest.group(1) if rest else ""


def test_headline_keeps_the_sentence_through_an_abbreviation():
    lede, rest = _concl(f"{FIRST} {REST}")
    assert lede == FIRST
    assert rest == REST


def test_headline_still_splits_at_the_first_sentence():
    lede, rest = _concl("payment restarted at 01:10. checkout recovered after. Done!")
    assert lede == "payment restarted at 01:10."
    assert rest == "checkout recovered after. Done!"


@pytest.mark.parametrize(
    "summary",
    [f"{FIRST} {REST}", "One sentence only, i.e. no split", "Ends in i.e. "],
)
def test_nothing_of_the_summary_is_dropped(summary):
    lede, rest = _concl(summary)
    assert " ".join(f"{lede} {rest}".split()) == " ".join(summary.split())


def test_opening_keeps_the_sentence_through_an_abbreviation():
    assert opening(f"{FIRST} {REST}") == FIRST

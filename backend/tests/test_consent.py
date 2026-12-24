import pytest

from app.agent.consent import is_yes


@pytest.mark.parametrize(
    "message",
    [
        *("yes", "Yes!", "YES please", "yep", "ok", "sure, go ahead", "go ahead", "place it"),
        *("confirm", "yes, order it", "haan", "haan ji", "ha kar do", "order kar do", "हाँ", "👍"),
        *("Perfect, place the order.", "yes I approve the amount"),
        *("ok thanks", "sure, please", "perfect!", "ठीक है", "ji"),
    ],
)
def test_yes(message):
    assert is_yes(message)


@pytest.mark.parametrize(
    "message",
    [
        *("no", "nope", "nahi", "नहीं", "not yet", "don't", "don’t place it", "cancel", "wait"),
        *("yes but make it two", "ok, 3 of them", "yes with another dosa", "ok what about dessert"),
        *("yes?", "is it spicy?", "how long", "", "   ", "hmm", "biryani", "eyes", "tokyo"),
        *("perfect choice", "ok nice", "sure looks spicy", "absolutely delicious", "thank you"),
        *("haan lekin kam teekha", "swap it", "would I say yes if it was cheaper"),
    ],
)
def test_not_yes(message):
    assert not is_yes(message)

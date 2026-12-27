import pytest

from app.agent.consent import is_yes


@pytest.mark.parametrize(
    "message",
    [
        *("yes", "Yes!", "YES please", "yep", "ok", "sure, go ahead", "go ahead", "place it"),
        *("confirm", "yes, order it", "haan", "haan ji", "ha kar do", "order kar do", "हाँ", "👍"),
        *("Perfect, place the order.", "yes I approve the amount"),
        *("ok thanks", "sure, please", "perfect!", "ठीक है", "ji"),
        *("यस", "यस प्लीज", "ऑर्डर कर दो", "हां कर दीजिए।", "ओके", "haan bhai order kar do"),
        *("yes that looks good", "yes please go ahead and place the order", "do it", "yes do it"),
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
        # A yes to something else, or a yes with a wish that the preview does not have
        *("yes and a coke", "yeah show me desserts", "yes I am allergic to dairy", "yes I'm vegan"),
        *("confirm the address first", "go ahead and show me the menu", "order it for tomorrow"),
        *("place it in my office", "yeah its too expensive", "haan aur ek lassi bhi", "yes, two"),
        *("haan do", "हां दो", "हां और एक लस्सी", "yes 👎", "yes for my friend too"),
    ],
)
def test_not_yes(message):
    assert not is_yes(message)


def test_yes_may_repeat_a_dish_from_the_preview():
    assert is_yes("yes, order the masala dosa", "Masala Dosa (Large)")
    assert not is_yes("yes, order the masala dosa", "Gulab Jamun")
    assert not is_yes("yes and another masala dosa", "Masala Dosa (Large)")
    assert not is_yes("I like masala dosa", "Masala Dosa (Large)")

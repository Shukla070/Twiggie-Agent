"""Did the person say yes? Decided by code, because a model can be talked into hearing a yes.

It is strict on purpose. A missed yes costs one more question. A false yes costs money.

Every word must be known. A list of words that forbid a yes can never be complete: "yes and a coke"
or "yes, I am allergic to dairy" contain no forbidden word, but they are not a yes to the preview.
"""

import re

YES = {
    *("yes", "y", "yeah", "yep", "yup", "ya", "confirm", "confirmed", "proceed", "approve"),
    *("approved", "👍", "✅", "haan", "han", "haa", "bilkul", "kardo", "karo"),
    *("हाँ", "हां", "यस", "येस", "बिल्कुल", "करो"),
}
# Only a yes when nothing else is said. "Perfect choice" praises the dish and orders nothing.
YES_ALONE = {
    *("ok", "okay", "sure", "perfect", "absolutely", "definitely", "ha", "ji"),
    *("जी", "ठीक", "ओके"),
}
POLITE = {"please", "pls", "thanks", "thank", "you", "genie", "है", "प्लीज", "🙏", "😊", "🙂"}
# These count as one word. "Do" and "दो" alone also mean two in Hindi, so they are not harmless.
YES_PHRASES = re.compile(
    r"\b(go ahead and|go ahead|(place|order|do) it|place (the|my|this) order"
    r"|order kar (do|dijiye)|order kar|kar (do|dijiye))\b"
    r"|(?<!\S)कर (दो|दीजिए|दीजिये)(?!\S)"
)
# May stand next to a yes, because they do not ask for anything else.
HARMLESS = {
    *("i", "it", "its", "this", "that", "thats", "the", "my", "is", "to", "me", "now"),
    *("order", "place", "amount", "total", "all", "want", "correct", "right", "fine", "good"),
    *("great", "looks", "sounds", "bhai", "yaar", "theek", "thik", "hai", "accha", "acha"),
    *("ऑर्डर", "भाई", "अच्छा", "सही"),
}


def is_yes(message: str, dishes: str = "") -> bool:
    """`dishes`: the names in the preview, so that "yes, order the masala dosa" also counts."""
    said = _words(YES_PHRASES.sub(" yes ", " ".join(_words(message))))
    if YES.intersection(said):
        return set(said) <= YES | YES_ALONE | POLITE | HARMLESS | set(_words(dishes))
    return bool(YES_ALONE.intersection(said)) and set(said) <= YES_ALONE | POLITE


def has_a_yes(message: str) -> bool:
    """A yes with something else around it, such as "yes and a coke"."""
    return bool(YES.intersection(_words(message)))


def _words(text: str) -> list[str]:
    """A question mark stays, as a word that nobody knows."""
    text = text.lower().replace("'", "").replace("’", "").replace("?", " ? ")
    return [word for word in re.split(r"[\s,.!;:()*\"।-]+", text) if word]

"""Did the person say yes? Decided by code, because a model can be talked into hearing a yes.

It is strict on purpose. A missed yes costs one more question. A false yes costs money.
"""

import re

YES = {
    *("yes", "y", "yeah", "yep", "yup", "ya", "confirm", "confirmed", "proceed", "approve"),
    *("approved", "👍", "✅", "haan", "han", "haa", "bilkul", "kardo", "karo", "हाँ", "हां"),
}
# Only a yes when nothing else is said. "Perfect choice" praises the dish and orders nothing.
YES_ALONE = {
    *("ok", "okay", "sure", "perfect", "absolutely", "definitely", "ha", "ji", "जी", "ठीक"),
}
POLITE = {"please", "pls", "thanks", "thank", "you", "genie", "है"}
YES_PHRASES = ("go ahead", "place it", "place the order", "order it", "order kar", "kar do")

# Any of these means the message is not a plain yes: a no, a change, or a question.
NOT_YES = {
    *("no", "nope", "not", "dont", "never", "cancel", "stop", "wait", "hold", "later", "if"),
    *("but", "instead", "change", "swap", "replace", "remove", "add", "make", "more", "less"),
    *(
        "two",
        "three",
        "four",
        "five",
        "extra",
        "another",
        "different",
        "without",
        "except",
        "only",
        "maybe",
        "what",
        "how",
        "why",
    ),
    *("when", "which", "where", "nahi", "nahin", "nahii", "mat", "ruko", "lekin", "नहीं", "मत"),
}


def is_yes(message: str) -> bool:
    text = message.lower().replace("'", "").replace("’", "")
    # "ok, 3 of them" is a change, not a yes.
    if "?" in text or any(letter.isdigit() for letter in text):
        return False
    words = re.split(r"[\s,.!;:()\"-]+", text)
    if NOT_YES.intersection(words):
        return False
    if YES.intersection(words) or any(phrase in " ".join(words) for phrase in YES_PHRASES):
        return True
    said = {word for word in words if word} - POLITE
    return bool(said) and said <= YES_ALONE

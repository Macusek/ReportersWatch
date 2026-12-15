"""Conservative PL/EN lexical rules shared by image and speech adapters."""

import re
import unicodedata

PATTERNS = (
    re.compile(
        r"[A-Z0-9._%+-]+\s*@\s*[A-Z0-9-]+(?:\s*\.\s*[A-Z0-9-]+)*\s*\.\s*[A-Z]{2,}", re.IGNORECASE
    ),
    re.compile(r"(?<!\d)(?:\+48[ .-]?)?(?:\d[ .(),-]?){8,10}\d(?!\d)"),
    re.compile(
        r"\b(?:imię i nazwisko|nazwisko|full name|name|adres|address)\s*:\s*\S",
        re.IGNORECASE,
    ),
)
SPOKEN_LABEL = re.compile(
    r"\b(?:(?P<phone>numer telefonu(?: to)?|phone number(?: is)?)|m[oó]j adres to|my address is|"
    r"nazywam się|my (?:full )?name is)\b",
    re.IGNORECASE,
)
SPOKEN_NUMBER_CONTINUATION = re.compile(
    r"^[\s,.:;–-]*(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"jeden|dwa|trzy|cztery|pięć|sześć|siedem|osiem|dziewięć|dwanaście|"
    r"sto|dwieście|trzysta|czterysta|\w+set|\w+dzieści|\w+dziesiąt)\b",
    re.IGNORECASE,
)


def contains_pii(text: str) -> bool:
    normalized = unicodedata.normalize("NFKC", text)
    return any(pattern.search(normalized) for pattern in PATTERNS)

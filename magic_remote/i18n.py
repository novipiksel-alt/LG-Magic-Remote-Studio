"""Centralni katalog, dinamičke poruke i jezik operativnog sistema."""
from functools import lru_cache
import re
from pathlib import Path

LANGUAGES = {"sr_Latn": "Srpski (latinica)", "en": "English", "de": "Deutsch", "fr": "Français"}
current = "sr_Latn"


def detect(languages):
    for candidate in languages:
        language = candidate.replace("-", "_").split("_")[0].lower()
        if language == "sr":
            return "sr_Latn"
        if language in LANGUAGES:
            return language
    return "en"


def set_language(code):
    global current
    current = code if code in LANGUAGES else "en"


def _read_catalog():
    exact, patterns = {}, []
    for line in (Path(__file__).parent / "locales/messages.psv").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        source, en, de, fr = line.split("|")
        entry = {"en": en, "de": de or en, "fr": fr or en}
        if not re.search(r"\{\d+\}", source):
            exact[source] = entry
            continue
        parts = re.split(r"(\{\d+\})", source)
        expression = "".join("(.+?)" if index % 2 else re.escape(part) for index, part in enumerate(parts))
        patterns.append((len(source) - 3 * (len(parts)//2), re.compile(expression), entry))
    patterns.sort(key=lambda item: item[0], reverse=True)
    return exact, tuple((pattern, entry) for _, pattern, entry in patterns)


EXACT, PATTERNS = _read_catalog()


@lru_cache(maxsize=4096)
def for_language(text, language):
    if not text or language == "sr_Latn":
        return text
    if text in EXACT:
        return EXACT[text][language]
    if "\n" in text:
        return "\n".join(for_language(line, language) for line in text.split("\n"))
    for pattern, translations in PATTERNS:
        match = pattern.fullmatch(text)
        if match:
            values = [for_language(value, language) if value != text else value for value in match.groups()]
            return translations[language].format(*values)
    if text.count(" · "):
        return " · ".join(for_language(part, language) for part in text.split(" · "))
    return text


def tr(text):
    return for_language(text, current)

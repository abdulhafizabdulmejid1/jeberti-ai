from __future__ import annotations

import re

# Common Amharic transliteration tokens used in Telegram groups
_TRANSLIT_MARKERS = {
    "selam", "salam", "selaam", "asela", "wealekum", "wealeykum", "merhaba",
    "yehun", "yehun", "meset", "mekfel", "keflu", "kifeya", "kifya", "birr", "bir",
    "hawasa", "guzo", "meche", "mechi", "sint", "new", "newe", "aydelem", "ishi",
    "esh", "eshi", "algebanim", "min", "man", "manew", "yit", "yet", "tishert",
    "samnt", "samint", "wer", "keter", "yemich", "endiet", "endet", "indet",
    "dehna", "amsegenalew", "ameseginalehu", "tebarek", "insha", "allah", "mashallah",
    "alhamdulillah", "bro", "enkuan", "kefey", "temari", "temariwoch", "yehe",
}


def detect_language(text: str) -> str:
    """Return one of: 'amharic', 'english', 'translit', 'mixed'."""
    if not text:
        return "amharic"

    has_ethiopic = bool(re.search(r"[\u1200-\u137f]", text))
    latin_words = [w.lower() for w in re.findall(r"[A-Za-z]+", text)]
    has_latin = len(latin_words) > 0

    if has_ethiopic and has_latin:
        # Ignore short acronyms like ETB or ID or @aljeberti8bot
        meaningful_latin = [w for w in latin_words if len(w) > 3 and w not in {"etb", "bot", "http", "https"}]
        if meaningful_latin:
            return "mixed"
        return "amharic"
    if has_ethiopic:
        return "amharic"
    if has_latin:
        hits = sum(1 for w in latin_words if w in _TRANSLIT_MARKERS)
        if hits >= 1:
            return "translit"
        return "english"
    return "amharic"

import re
from pypinyin.contrib.tone_convert import to_tone
from .db import connect

HAN = re.compile(r"[\u3400-\u9fff\U00020000-\U0002fa1f]")


def tone_marks(value):
    return " ".join(to_tone(s.replace("u:", "v")) for s in value.split())


def lookup(term):
    with connect() as db:
        rows = db.execute("SELECT * FROM dictionary WHERE simplified=? LIMIT 30", (term,)).fetchall()
    # CC-CEDICT convention capitalizes proper-name readings. Common readings
    # come first, but surname/name entries remain available.
    rows = sorted(rows, key=lambda r: (r['pinyin'][:1].isupper() or r['definition'].lower().startswith(('surname ', 'variant of ')),))
    return [dict(chinese=r["simplified"], pinyin=tone_marks(r["pinyin"]), definition=r["definition"]) for r in rows]


def candidates(text, index):
    # Return every dictionary word containing the selected character, longest first.
    found = []
    for size in range(min(8, len(text)), 0, -1):
        for start in range(max(0, index-size+1), min(index+1, len(text)-size+1)):
            word = text[start:start+size]
            if not all(HAN.fullmatch(c) for c in word):
                continue
            for entry in lookup(word):
                found.append({**entry, "start": start, "length": size})
    return found

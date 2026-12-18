"""Rank course mentions against one bound catalog. Never infer enrollment or credit."""
import re
import unicodedata
from functools import lru_cache

_PARTS = {"一": "1", "二": "2", "三": "3", "四": "4", "五": "5", "六": "6",
          "上": "1", "下": "2", "i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6"}


@lru_cache(maxsize=4096)
def parts(name):
    text = re.sub(r"[\s()（）·_\-]+", "", unicodedata.normalize("NFKC", name)).lower()
    suffix = re.search(r"(?<=[\u4e00-\u9fff])([一二三四五六上下]|i{1,3}|iv|vi?|[1-9]\d?)$", text)
    if not suffix:
        return text, ""
    return text[:suffix.start()], _PARTS.get(suffix[1], suffix[1])


def rank_mention(label, catalog):
    query, part = parts(label)
    ranked = []
    for code, row in catalog.items():
        title, number = parts(row["name"])
        if code.casefold() == label.casefold():
            return {"code": code, "options": [code]}
        if len(query) < 2 or (part and number and part != number):
            continue
        if query == title:
            score = 4
        elif query in title:
            score = 3
        elif title.startswith(query[0]) and len(title) <= len(query)*2+1:
            # Abbreviations retain the original character order.
            rest = iter(title)
            if not all(c in rest for c in query):
                continue
            # Two-character contractions often take the first character of each half.
            score = 2.5 if len(title) == 4 and query == title[::2] else 2
        else:
            continue
        if part != number:
            score = 1
        ranked.append((-score, len(title), code))
    ranked.sort()
    codes = [code for _, _, code in ranked[:10]]
    unique = ranked and (len(ranked) == 1 or ranked[0][0] < ranked[1][0])
    return {"code": codes[0] if unique and ranked[0][0] <= -2 else "", "options": codes}


def bare_list(message, mentions):
    if not mentions:
        return False
    remainder = [s.strip() for s in re.split(r"[,，、;；\n。]+", message)
                 if s.strip() and s.strip() not in mentions]
    # Allow a self-description alongside a list, but leave substantive questions to the agent.
    return not remainder or (len(remainder) == 1 and re.fullmatch(
        r"(?:我(?:是|在读|学的是)|本人(?:是)?).{1,24}(?:学院|专业|学生|年级|本科生|级)", remainder[0]) is not None)


def catalog_list(message, catalog):
    """Recognize list structure, without classifying questions by their topic."""
    tokens = [s.strip() for s in re.split(r"[,，、;；\n。]+", message) if s.strip()]
    if len(tokens) < 2 or len(tokens) > 41:
        return []
    matches = [s for s in tokens if len(s) <= 40 and rank_mention(s, catalog)["options"]]
    return matches if len(matches) >= 2 and len(matches) >= len(tokens)-1 else []

"""Name normalization for entity matching. Choices are in docs/decisions.md.

A company name becomes (core, suffix): the core is romanized, uppercased and stripped of
punctuation; the legal form (Inc, LLC, Ltd, 株式会社, ПАО, ...) is split off into its own
field so "X Inc" vs "X LLC" stays visible as weak evidence against a match instead of being
erased. Person names keep FCC's "Last, First Middle" order; no nickname table is used.

Known limits (state in ASSUMPTIONS.md): anyascii reads Japanese kanji as Chinese pinyin and
Japanese kana phonetically ("dokomo" for ドコモ), so Japanese names mostly match through the
English or transliterated names GLEIF lists alongside them.
"""

from __future__ import annotations

import itertools
import re
import unicodedata

from anyascii import anyascii

# Legal forms written in non-Latin scripts, replaced before romanization by the Latin form
# they correspond to (romanized they'd become syllables like "ZHU SHI HUI SHE"), so that
# 株式会社 compares with "KK" and 有限公司 with "Limited". Longest first.
NATIVE_FORMS = {
    "株式会社": "KK", "有限会社": "YK", "合同会社": "GK", "合資会社": "GOSHI KAISHA",
    "合名会社": "GOMEI KAISHA", "股份有限公司": "CO LIMITED", "有限责任公司": "LIMITED",
    "有限責任公司": "LIMITED", "有限公司": "LIMITED", "주식회사": "CO LTD",
    "유한회사": "YUHAN HOESA", "ООО": "OOO", "ОАО": "OAO", "ЗАО": "ZAO", "ПАО": "PAO",
    "ЧАО": "CHAO", "АО": "AO",
}  # fmt: skip
_NATIVE = re.compile("|".join(sorted(map(re.escape, NATIVE_FORMS), key=len, reverse=True)))

# Legal-form tokens split off the end of a name (after punctuation is removed, so
# "L.L.C." arrives as "LLC"). Multi-word forms are matched as token sequences.
SUFFIXES = {
    "INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "LLC", "LC", "LTD",
    "LIMITED", "LP", "LLP", "LLLP", "PLLC", "PLC", "PC", "PA", "NA", "GMBH", "AG", "KG",
    "SE", "SA", "SAS", "SARL", "SRL", "SPA", "BV", "NV", "AB", "AS", "ASA", "OY", "OYJ",
    "KK", "PTE", "PTY", "BHD", "SDN", "LTDA", "SL", "SAB", "CV", "DE", "PJSC", "JSC", "OJSC",
    "CJSC", "OOO", "OAO", "ZAO", "PAO", "AO", "TBK", "YK", "GK", "CHAO",
}  # fmt: skip
MULTI_SUFFIXES = [
    ("KABUSHIKI", "KAISHA"), ("GOSHI", "KAISHA"), ("GOMEI", "KAISHA"), ("YUGEN", "KAISHA"),
    ("YUHAN", "HOESA"),
    ("LIMITED", "LIABILITY", "COMPANY"), ("LIMITED", "PARTNERSHIP"),
    ("PUBLIC", "LIMITED", "COMPANY"), ("PRIVATE", "LIMITED"),
]  # fmt: skip
# Legal forms that usually come first (e.g. Russian "PAO MTS", Indonesian "PT Telkom").
# Spelled-out and abbreviated forms of one legal form compare as equal.
SUFFIX_CANONICAL = {
    "INCORPORATED": "INC", "CORPORATION": "CORP", "LIMITED": "LTD", "COMPANY": "CO",
    "LIMITED LIABILITY COMPANY": "LLC", "LIMITED PARTNERSHIP": "LP",
    "PUBLIC LIMITED COMPANY": "PLC", "KABUSHIKI KAISHA": "KK", "YUGEN KAISHA": "YK",
    "PRIVATE LIMITED": "PRIVATE LTD",
}  # fmt: skip
PREFIXES = {"OOO", "OAO", "ZAO", "PAO", "AO", "CHAO", "PJSC", "JSC", "OJSC", "CJSC", "PT",
            "KK", "YK", "GK", "THE"}  # fmt: skip

_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")
_INNER_AMP = re.compile(r"(?<=[A-Za-z])&(?=[A-Za-z])")


def _is_latin(ch: str) -> bool:
    return ch.isascii() or "LATIN" in unicodedata.name(ch, "")


def _romanize(text: str) -> str:
    """Latin letters (with or without accents) stay in place; each run of other-script
    characters is romanized as separate words, since anyascii runs syllables together
    ("中国联通" -> "ZhongGuoLianTong")."""
    out = []
    for latin, run in itertools.groupby(text, key=_is_latin):
        run = "".join(run)
        out.append(anyascii(run) if latin else f" {_CAMEL.sub(' ', anyascii(run))} ")
    return "".join(out)


def _tokens(name: str) -> list[str]:
    name = _NATIVE.sub(lambda m: f" {NATIVE_FORMS[m.group()]} ", name)
    text = _romanize(_INNER_AMP.sub("", name))  # AT&T -> ATT
    text = text.upper().replace("&", " AND ")
    text = re.sub(r"(?<=\b[A-Z])\.(?=[A-Z]\b)", "", text)  # L.L.C. -> LLC., U.S. -> US.
    text = re.sub(r"[^A-Z0-9]+", " ", text)
    return text.split()


def normalize_person(name: str | None) -> str | None:
    """Romanized, uppercased, punctuation-free; word order kept as written."""
    if not name:
        return None
    return " ".join(_tokens(name)) or None


def normalize_company(name: str | None) -> tuple[str | None, str | None]:
    """(core, suffix). Suffix is the legal-form words found, sorted and joined by spaces,
    so the same forms in a different order compare equal."""
    if not name:
        return None, None
    tokens = _tokens(name)
    found: list[str] = []
    while len(tokens) > 1 and tokens[0] in PREFIXES:
        found.append(tokens.pop(0))
    changed = True
    while changed and len(tokens) > 1:
        changed = False
        for multi in MULTI_SUFFIXES:
            n = len(multi)
            if len(tokens) > n and tuple(tokens[-n:]) == multi:
                found.insert(0, " ".join(tokens[-n:]))
                del tokens[-n:]
                changed = True
        if len(tokens) > 1 and tokens[-1] in SUFFIXES:
            found.insert(0, tokens.pop())
            changed = True
        elif len(tokens) > 1 and tokens[-1] == "AND" and found:  # "X & Co" -> "X AND"
            tokens.pop()
            changed = True
    core = " ".join(tokens) or None
    forms = {SUFFIX_CANONICAL.get(f, f) for f in found if f != "THE"}
    suffix = " ".join(sorted(" ".join(forms).split())) or None
    return core, suffix

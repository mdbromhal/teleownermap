"""Splink models for the three matching runs. Choices are in docs/decisions.md.

- org_fcc:    FRN companies/government/unclassified with each other (a company's FRNs)
- org_gleif:  FRN companies/government/unclassified with GLEIF records
- person_fcc: FRN people with each other

Name m-probabilities are set by hand (NAME_M); every other parameter is learned without
labels: u from seeded random pairs, m by expectation maximisation on pairs with the same
name (where the name is held fixed, so EM separates same entity from same-named different
entity). The hand-labeled pairs are kept for evaluation only.
"""

from __future__ import annotations

from dataclasses import dataclass

import splink.comparison_level_library as cll
import splink.comparison_library as cl
from splink.blocking_rule_library import CustomRule

SEED = 774
U_MAX_PAIRS = 5e6
NOT_SAME = "l.entity_id <> r.entity_id"


# How often two records of the same entity have an identical / very similar / fairly
# similar / different name. Set by hand (docs/decisions.md), because unsupervised EM on FCC
# data learns "shares an office or contact details" instead of "same entity" and drives
# these values to nonsense; every other parameter is learned from the data.
NAME_M = (0.85, 0.07, 0.05, 0.03)


def name_comparison() -> cl.CustomComparison:
    exact, jw95, jw88, other = NAME_M
    return cl.CustomComparison(
        [
            cll.NullLevel("name_core"),
            cll.ExactMatchLevel("name_core", term_frequency_adjustments=True).configure(
                m_probability=exact, fix_m_probability=True
            ),
            cll.JaroWinklerLevel("name_core", 0.95).configure(
                m_probability=jw95, fix_m_probability=True
            ),
            cll.JaroWinklerLevel("name_core", 0.88).configure(
                m_probability=jw88, fix_m_probability=True
            ),
            cll.ElseLevel().configure(m_probability=other, fix_m_probability=True),
        ],
        output_column_name="name_core",
        comparison_description="Name",
    )


def address_comparison() -> cl.CustomComparison:
    """Most specific shared address hash wins: full address, then ZIP, then city."""
    missing = " AND ".join(f"{c}_{{s}} IS NULL" for c in ("full_hashes", "zip_hashes",
                                                          "city_hashes"))  # fmt: skip
    return cl.CustomComparison(
        [
            cll.CustomLevel(
                f"({missing.format(s='l')}) OR ({missing.format(s='r')})", "No address"
            ).configure(is_null_level=True),
            cll.ArrayIntersectLevel("full_hashes", 1).configure(label_for_charts="Same address"),
            cll.ArrayIntersectLevel("zip_hashes", 1).configure(label_for_charts="Same ZIP"),
            cll.ArrayIntersectLevel("city_hashes", 1).configure(label_for_charts="Same city"),
            cll.ElseLevel(),
        ],
        output_column_name="address",
        comparison_description="Address",
    )


def contact_comparison() -> cl.CustomComparison:
    """Shared address, phone and email counted once (most specific shared item wins),
    because affiliates run from one office share all three; counting them separately
    triple-counts one fact (docs/decisions.md)."""
    cols = ("full_hashes", "zip_hashes", "city_hashes", "phone_hashes", "email_hashes")
    missing = " AND ".join(f"{c}_{{s}} IS NULL" for c in cols)
    phone_or_email = cll.Or(cll.ArrayIntersectLevel("phone_hashes", 1),
                            cll.ArrayIntersectLevel("email_hashes", 1))  # fmt: skip
    return cl.CustomComparison(
        [
            cll.CustomLevel(
                f"({missing.format(s='l')}) OR ({missing.format(s='r')})", "No contact details"
            ).configure(is_null_level=True),
            cll.ArrayIntersectLevel("full_hashes", 1).configure(label_for_charts="Same address"),
            phone_or_email.configure(label_for_charts="Same phone or email"),
            cll.ArrayIntersectLevel("zip_hashes", 1).configure(label_for_charts="Same ZIP"),
            cll.ArrayIntersectLevel("city_hashes", 1).configure(label_for_charts="Same city"),
            cll.ElseLevel(),
        ],
        output_column_name="contact",
        comparison_description="Contact details",
    )


def suffix_comparison() -> cl.ExactMatch:
    return cl.ExactMatch("suffix")


@dataclass(frozen=True)
class Run:
    name: str
    tables: tuple[str, ...]
    link_type: str
    comparisons: tuple
    blocking: tuple[CustomRule, ...]
    em_blocking: tuple[CustomRule, ...]
    deterministic: tuple[str, ...]  # rules almost certain to be matches, for the prior


def _rule(sql: str, *, explode: str | None = None, dedupe: bool = True) -> CustomRule:
    if dedupe:
        sql = f"{sql} AND {NOT_SAME}"
    return CustomRule(sql, arrays_to_explode=[explode] if explode else None)


def runs() -> dict[str, Run]:
    """Candidates must have similar names: pairs that only share contact details are
    "shares contact details" evidence (shared_contacts), not possibly-same candidates."""

    def org(dedupe: bool):
        return (
            _rule("l.name_core = r.name_core", dedupe=dedupe),
            _rule(
                "l.name_token1 = r.name_token1 AND jaro_winkler_similarity(l.name_core, "
                "r.name_core) >= 0.88",
                dedupe=dedupe,
            ),
            _rule(
                "l.zip_hashes = r.zip_hashes AND l.name_token1 = r.name_token1",
                explode="zip_hashes",
                dedupe=dedupe,
            ),
        )

    return {
        "org_fcc": Run(
            "org_fcc", ("match_input_fcc_org",), "dedupe_only",
            (name_comparison(), suffix_comparison(), contact_comparison(),
             cl.ExactMatch("entity_type")),
            org(True),
            (_rule("l.name_core = r.name_core"),),
            ("l.name_core = r.name_core AND l.suffix = r.suffix "
             "AND list_has_any(l.full_hashes, r.full_hashes)",),
        ),
        "org_gleif": Run(
            "org_gleif", ("match_input_fcc_org", "match_input_gleif"), "link_only",
            (name_comparison(), suffix_comparison(), address_comparison(),
             cl.ExactMatch("entity_type")),
            org(False),
            (_rule("l.name_core = r.name_core", dedupe=False),),
            ("l.name_core = r.name_core AND l.suffix = r.suffix "
             "AND list_has_any(l.zip_hashes, r.zip_hashes)",),
        ),
        "person_fcc": Run(
            "person_fcc", ("match_input_fcc_person",), "dedupe_only",
            (name_comparison(), contact_comparison()),
            (_rule("l.name_core = r.name_core"),
             _rule("l.zip_hashes = r.zip_hashes AND l.name_token1 = r.name_token1",
                   explode="zip_hashes")),
            (_rule("l.name_core = r.name_core"),),
            ("l.name_core = r.name_core AND list_has_any(l.full_hashes, r.full_hashes)",),
        ),
    }  # fmt: skip

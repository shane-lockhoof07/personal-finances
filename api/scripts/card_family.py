"""Single source of truth for mapping a specific card to its card family.

Card *variants* that share an identical statement structure (Capital One Venture
vs Venture X, Citi Custom vs Double, Amex Blue vs Delta) cannot be told apart by
content, so the parser may label the same purchase differently across re-parses.
Transaction de-duplication therefore keys on the FAMILY, not the specific card,
so a Venture-vs-Venture-X relabel never produces a phantom duplicate.

``card_issuer`` (the specific card) is still stored and displayed; ``card_family``
is the coarse identity used only for dedup. Keep this mapping in sync with the
card_name values in scripts/parser_config.yaml.
"""

# Specific card_name (lowercased) -> family. Anything not listed falls back to
# itself (so discover/wells_fargo/bilt/generic are their own family).
_CARD_TO_FAMILY = {
    "capone_venture": "capital_one",
    "capone_venture_x": "capital_one",
    "citi_custom": "citi",
    "citi_double": "citi",
    "amex_blue": "amex",
    "amex_delta": "amex",
}


def card_family(card_issuer) -> str:
    """Return the family for a card_issuer (case-insensitive).

    Unknown/None values fall back to the lowercased issuer itself, so a card with
    no variant siblings (discover, wells_fargo, bilt) is its own family and an
    unrecognized issuer still gets a stable, non-null family for dedup.
    """
    key = (card_issuer or "").strip().lower()
    if not key:
        return ""
    return _CARD_TO_FAMILY.get(key, key)

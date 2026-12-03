"""
Content-based card detection helpers used by the upload endpoint.

The detection logic itself lives in the parser framework (ParserRegistry selects
a parser by a file's column signature). This module is a thin wrapper that
exposes that logic over raw uploaded bytes and maps a card type to its canonical
on-disk filename.
"""

import os

from scripts.parser_framework import ParserRegistry, read_header_signature

# Canonical card_type -> on-disk filename stem. Defaults to the card_type itself;
# the only exception is Wells Fargo, which the filename-based fallbacks match by
# the keyword "wellsfargo" (no underscore).
CARD_TYPE_TO_FILENAME = {"wells_fargo": "wellsfargo"}


def canonical_filename(card_type: str) -> str:
    """Return the on-disk filename for a card type (e.g. 'wells_fargo' -> 'wellsfargo.csv')."""
    stem = CARD_TYPE_TO_FILENAME.get(card_type, card_type)
    return f"{stem}.csv"


def _config_path() -> str:
    return os.path.abspath(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "parser_config.yaml")
    )


def detect_card_family(file_bytes: bytes):
    """Detect the card family from uploaded bytes via the parser registry.

    Returns a canonical card_type (family default) or None if the file's
    structure matches no card (the caller then routes it to the generic parser).
    """
    separator, header_cols = read_header_signature(file_bytes)
    if not header_cols:
        return None

    registry = ParserRegistry(_config_path())
    matches = [p for p in registry.parsers if p.can_parse_content(header_cols, separator)]
    if not matches:
        return None

    chosen = ParserRegistry._resolve_family(matches, separator)
    return chosen.config.card_name.lower()

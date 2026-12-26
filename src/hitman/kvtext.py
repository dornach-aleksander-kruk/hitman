"""Convert key/value pairs to and from editable text.

One pair per line (``key: value`` or ``key=value``); a leading ``#`` disables the pair.
"""

from __future__ import annotations

from hitman.models import KeyValue


def parse_pairs(text: str, separator: str) -> list[KeyValue]:
    pairs = []
    for raw in text.splitlines():
        line = raw.strip()
        enabled = not line.startswith("#")
        key, _, value = line.lstrip("#").partition(separator)
        if key.strip():
            pairs.append(KeyValue(key.strip(), value.strip(), enabled))
    return pairs


def format_pairs(pairs: list[KeyValue], separator: str) -> str:
    joiner = ": " if separator == ":" else separator
    return "\n".join(f"{'' if p.enabled else '# '}{p.key}{joiner}{p.value}" for p in pairs)

"""
Friendly Bengali display labels for the internal class metadata values.

These are DISPLAY names only — the source of truth for which classes exist is
always the book registry (see /classes endpoint). Any class value not in the map
falls back to a readable de-camel-cased form, so newly ingested classes still
render sensibly without a code change.
"""

_CLASS_LABELS_BN = {
    "Class6": "ষষ্ঠ শ্রেণি",
    "Class7": "সপ্তম শ্রেণি",
    "Class8": "অষ্টম শ্রেণি",
    "Class9": "নবম শ্রেণি",
    "Class10": "দশম শ্রেণি",
    "Class9-10": "নবম-দশম শ্রেণি",
    "Class11": "একাদশ শ্রেণি",
    "Class12": "দ্বাদশ শ্রেণি",
    "Class11-12": "একাদশ-দ্বাদশ শ্রেণি",
}

_CLASS_LABELS_EN = {
    "Class6": "Class 6",
    "Class7": "Class 7",
    "Class8": "Class 8",
    "Class9": "Class 9",
    "Class10": "Class 10",
    "Class9-10": "Class 9-10",
    "Class11": "Class 11",
    "Class12": "Class 12",
    "Class11-12": "Class 11-12",
}


def _fallback_label(value: str) -> str:
    """Turn e.g. 'Class9-10' → 'Class 9-10' for unknown values."""
    v = value.strip()
    if v.lower().startswith("class"):
        rest = v[5:].strip()
        return f"Class {rest}".strip()
    return v


def class_label(value: str, language: str = "bn") -> str:
    if not value:
        return ""
    table = _CLASS_LABELS_BN if language == "bn" else _CLASS_LABELS_EN
    return table.get(value) or _fallback_label(value)

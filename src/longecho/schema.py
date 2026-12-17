"""Reading a ``schema.yaml`` data dictionary, loosely.

Some producers describe their records in a ``schema.yaml`` beside the README:
each top-level key is a collection, with a record count and what its fields
mean. arkiv owns that shape (its SPEC, section 1.4). longecho only shows it,
so nothing here validates: an entry or a value of the wrong type is ignored,
and a file in any other shape describes nothing.
"""

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

from .readme import load_yaml, read_text

SCHEMA_NAME = "schema.yaml"

# Values and examples illustrate a field. Real files hold whole documents
# there, which belong in the data, not copied into every listing of it.
MAX_VALUE_LENGTH = 80

# An entry is a collection if it has at least one of these.
_COLLECTION_KEYS = frozenset({"description", "uri", "record_count", "fields", "metadata_keys"})


@dataclass(frozen=True)
class Field:
    """One field of a collection's records."""

    name: str
    type: Optional[str] = None
    count: Optional[int] = None
    description: Optional[str] = None
    values: list[str] = field(default_factory=list)
    example: Optional[str] = None


@dataclass(frozen=True)
class Collection:
    """One kind of record a source holds."""

    name: str
    record_count: Optional[int] = None
    description: Optional[str] = None
    uri: Optional[str] = None
    fields: list[Field] = field(default_factory=list)

    def to_json(self) -> dict:
        """As a plain dict, without the parts the schema says nothing about."""
        def stated(d: dict) -> dict:
            return {k: v for k, v in d.items() if v not in (None, [])}

        data = stated(asdict(self))
        if "fields" in data:
            data["fields"] = [stated(f) for f in data["fields"]]
        return data


def read_schema(folder: Path) -> list[Collection]:
    """The collections ``folder/schema.yaml`` describes; empty if none can be read."""
    text = read_text(folder / SCHEMA_NAME)
    parsed = load_yaml(text) if text else None
    if not isinstance(parsed, Mapping):
        return []
    return [
        _collection(_scalar(name) or "", entry)
        for name, entry in parsed.items()
        if isinstance(entry, Mapping) and not _COLLECTION_KEYS.isdisjoint(entry)
    ]


def _collection(name: str, entry: Mapping) -> Collection:
    return Collection(
        name=name,
        record_count=_count(entry.get("record_count")),
        description=_text(entry.get("description")),
        uri=_text(entry.get("uri")),
        fields=_fields(entry.get("fields")) + _fields(entry.get("metadata_keys")),
    )


def _fields(raw: object) -> list[Field]:
    if not isinstance(raw, Mapping):
        return []
    return [
        Field(
            name=_scalar(name) or "",
            type=_text(entry.get("type")),
            count=_count(entry.get("count")),
            description=_text(entry.get("description")),
            values=_values(entry.get("values")),
            example=_shortened(_scalar(entry.get("example"))),
        )
        for name, entry in raw.items()
        if isinstance(entry, Mapping)
    ]


def _text(value: object) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def _count(value: object) -> Optional[int]:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _scalar(value: object) -> Optional[str]:
    """A single value as text, or None for a missing or nested one."""
    if isinstance(value, str):
        return value
    if isinstance(value, date):  # YAML reads an unquoted 2025-01-31 as a date
        return value.isoformat()
    if isinstance(value, (bool, int, float)):
        return json.dumps(value)
    return None


def _shortened(text: Optional[str]) -> Optional[str]:
    if text is None or len(text) <= MAX_VALUE_LENGTH:
        return text
    return text[: MAX_VALUE_LENGTH - 3] + "..."


def _values(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [text for text in (_shortened(_scalar(v)) for v in value) if text is not None]

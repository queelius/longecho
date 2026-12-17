"""longecho -- compliance validator, discovery, and site builder for durable personal archives."""

__version__ = "0.6.1"

from .build import BuildResult, build_site
from .checker import (
    ComplianceResult,
    ComplianceWarning,
    EchoSource,
    Readme,
    WarningKind,
    check_compliance,
    find_warnings,
    parse_readme,
)
from .discovery import discover_sources, matches_query, search_sources
from .fixity import SealResult, VerifyReport, seal, verify
from .formats import (
    DURABILITY_CRITERIA,
    DURABLE_FORMAT_CATEGORIES,
    FORMATS,
    Format,
    Reader,
    format_for,
)
from .schema import Collection, Field

__all__ = [
    "DURABILITY_CRITERIA",
    "DURABLE_FORMAT_CATEGORIES",
    "FORMATS",
    "BuildResult",
    "Collection",
    "ComplianceResult",
    "ComplianceWarning",
    "EchoSource",
    "Field",
    "Format",
    "Reader",
    "Readme",
    "SealResult",
    "VerifyReport",
    "WarningKind",
    "__version__",
    "build_site",
    "check_compliance",
    "discover_sources",
    "find_warnings",
    "format_for",
    "matches_query",
    "parse_readme",
    "search_sources",
    "seal",
    "verify",
]

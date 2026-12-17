"""longecho compliance checker."""

import os
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from functools import cached_property
from pathlib import Path
from typing import Optional

from .formats import (
    DURABLE_EXTENSIONS,
    DURABLE_FORMAT_CATEGORIES,
    is_unrecognized,
    sidecar_base,
)
from .readme import Readme, is_readme_name, parse_readme
from .schema import Collection, read_schema
from .tree import SKIP_DIRECTORIES, StrPath, Tree, should_skip_directory

__all__ = [
    "DURABLE_EXTENSIONS",
    "DURABLE_FORMAT_CATEGORIES",
    "SKIP_DIRECTORIES",
    "ComplianceResult",
    "ComplianceWarning",
    "EchoSource",
    "Readme",
    "WarningKind",
    "assess",
    "check_compliance",
    "detect_durable_formats",
    "find_readme",
    "find_warnings",
    "is_durable_format",
    "is_source",
    "parse_readme",
    "should_skip_directory",
]

# The checksum list `seal` writes, and other tools write by the same name.
SUMS_NAME = "SHA256SUMS"

# Files that describe a directory or a code project rather than hold its
# data. They never count toward compliance and are not listed as data.
# READMEs, in any letter case, are handled by is_readme_name.
EXCLUDE_PATTERNS: set[str] = {
    SUMS_NAME,
    "CLAUDE.md", "CHANGELOG.md",
    ".gitignore", ".gitattributes",
    "pyproject.toml", "setup.py", "setup.cfg",
    "requirements.txt",
}

DEFAULT_FORMAT_SCAN_DEPTH: int = 2


@dataclass
class EchoSource:
    """A longecho-compliant data source."""

    path: Path
    readme_path: Path
    name: str
    description: str
    durable_formats: list[str] = field(default_factory=list)
    has_site: bool = False
    site_path: Optional[Path] = None
    frontmatter: Optional[dict] = None
    contents: Optional[list[dict]] = None
    # Every file this source owns, durable or not, sorted. Files inside nested
    # sources, site/, and skipped directories belong elsewhere.
    files: list[Path] = field(default_factory=list, repr=False)
    # Owned directories below the scan depth, which nothing looked inside.
    unscanned: list[Path] = field(default_factory=list, repr=False)

    @cached_property
    def warnings(self) -> list["ComplianceWarning"]:
        """Computed on first access, so a tree walk that never shows warnings
        never reads file contents."""
        return find_warnings(self.path, self.files, self.unscanned)

    @cached_property
    def collections(self) -> list[Collection]:
        """What this source's ``schema.yaml`` describes, read on first access.

        Empty when there is none, or when it is not in a shape we recognize.
        """
        return read_schema(self.path)

    def __str__(self) -> str:
        desc = self.description or "No description"
        if len(desc) > 60:
            desc = desc[:57] + "..."
        return f"{self.path}: {desc}"


class WarningKind(Enum):
    """Why a warning was raised. Warnings never change the compliance verdict."""

    UNRECOGNIZED_FORMAT = "unrecognized-format"
    SIDECAR_AT_RISK = "sidecar-at-risk"
    NOT_INSPECTED = "not-inspected"


@dataclass
class ComplianceWarning:
    """Something a future reader may lose, found while checking a source."""

    kind: WarningKind
    message: str
    paths: list[Path]


@dataclass
class ComplianceResult:
    """Result of a longecho compliance check."""

    compliant: bool
    path: Path
    reason: Optional[str] = None
    source: Optional[EchoSource] = None  # populated when compliant
    # What the walk found, kept so warnings can be computed on a failing result.
    files: list[Path] = field(default_factory=list, repr=False)
    unscanned: list[Path] = field(default_factory=list, repr=False)

    @cached_property
    def warnings(self) -> list[ComplianceWarning]:
        """Warnings for this directory, computed on first access."""
        if self.source is not None:
            return self.source.warnings
        return find_warnings(self.path, self.files, self.unscanned)

    def __str__(self) -> str:
        if self.compliant:
            return f"longecho-compliant: {self.path}"
        return f"Not longecho-compliant: {self.path} ({self.reason})"


def find_readme(path: Path) -> Optional[Path]:
    """Find README file at the root of a directory."""
    listing = Tree().listing(path)
    return Path(path) / listing.readme if listing and listing.readme else None


@dataclass
class _Inventory:
    """What one walk of a directory found."""

    durable: set[str]  # durable suffixes, from this source and nested ones
    owned: list[Path]  # files the source itself owns (see EchoSource.files)
    unscanned: list[Path]  # owned directories below max_depth, not looked into


def _suffix(name: str) -> str:
    return os.path.splitext(name)[1].lower()


def _is_durable_data(name: str) -> bool:
    """Whether a file name counts as data in a durable format."""
    return (
        _suffix(name) in DURABLE_EXTENSIONS
        and not is_readme_name(name)
        and name not in EXCLUDE_PATTERNS
    )


def _holds_data(name: str) -> bool:
    """Whether a directory name is one to look in for a source's data."""
    return name != "site" and not should_skip_directory(name)


def _has_durable_data(path: str, tree: Tree, depth: int) -> bool:
    listing = tree.listing(path)
    if listing is None:
        return False
    if any(_is_durable_data(name) for name in listing.files):
        return True
    return depth > 0 and any(
        _has_durable_data(os.path.join(path, name), tree, depth - 1)
        for name in listing.dirs
        if _holds_data(name)
    )


def is_source(path: StrPath, tree: Optional[Tree] = None) -> bool:
    """Whether a directory is a longecho source: a README, and durable data
    within two levels. The same verdict as ``check_compliance``, without
    reading the README or collecting anything.
    """
    tree = tree or Tree()
    listing = tree.listing(path)
    return (
        listing is not None
        and listing.readme is not None
        and _has_durable_data(os.fspath(path), tree, DEFAULT_FORMAT_SCAN_DEPTH)
    )


def _worth_reporting(path: str, tree: Tree) -> bool:
    """Whether an unscanned directory may hide data this source owns."""
    listing = tree.listing(path)
    if listing is None:
        return True  # unreadable, so certainly not inspected
    return bool(listing.files or listing.dirs) and not is_source(path, tree)


def _take_inventory(
    path: Path, tree: Tree, max_depth: int = DEFAULT_FORMAT_SCAN_DEPTH
) -> _Inventory:
    """Walk ``path`` once, collecting durable suffixes and the source's own files.

    Durable suffixes count from nested sources too, so an archive whose data
    lives entirely in sub-sources is compliant. ``site/`` and tool directories
    (``SKIP_DIRECTORIES``) are not entered at all: a viewer or a dependency
    folder is not the data. Ownership stops at nested sources. A directory
    that has a README but no durable data is not a source, so it stays with
    this one, README included; otherwise its files would belong to nobody.
    """
    durable: set[str] = set()
    owned_files: list[str] = []
    unscanned: list[str] = []

    def scan(folder: str, depth: int, owned: bool) -> None:
        listing = tree.listing(folder)
        if listing is None:
            return
        if depth > 0 and owned and is_source(folder, tree):
            owned = False  # a nested source owns what is under it
        for name in listing.files:
            if _is_durable_data(name):
                durable.add(_suffix(name))
            elif name in EXCLUDE_PATTERNS or (depth == 0 and is_readme_name(name)):
                continue
            if owned:
                owned_files.append(os.path.join(folder, name))
        for name in listing.dirs:
            if not _holds_data(name):
                continue
            child = os.path.join(folder, name)
            if depth < max_depth:
                scan(child, depth + 1, owned)
            elif owned and _worth_reporting(child, tree):
                unscanned.append(child)

    scan(os.fspath(path), 0, owned=True)
    return _Inventory(
        durable=durable,
        owned=[Path(p) for p in sorted(owned_files)],
        unscanned=[Path(p) for p in unscanned],
    )


def detect_durable_formats(path: Path, max_depth: int = DEFAULT_FORMAT_SCAN_DEPTH) -> list[str]:
    """Detect durable file formats in a directory up to max_depth."""
    return sorted(_take_inventory(Path(path), Tree(), max_depth).durable)


def _nonempty(path: Path) -> bool:
    try:
        return path.stat().st_size > 0
    except OSError:  # a live database can remove its sidecar mid-walk
        return False


def find_warnings(
    root: Path, files: list[Path], unscanned: Sequence[Path] = ()
) -> list[ComplianceWarning]:
    """Warn about owned files a future reader may be unable to open or may lose.

    A file outside the format list is only a problem when it is not UTF-8
    text either: a text editor opens a .py or a LICENSE as well as a .txt.
    """
    warnings: list[ComplianceWarning] = []
    unrecognized: dict[str, list[Path]] = defaultdict(list)

    for f in files:
        paired = sidecar_base(f)
        if paired is not None:
            base, sidecar = paired
            risk = sidecar.describe_risk(base.relative_to(root).as_posix())
            if risk and _nonempty(f):
                warnings.append(ComplianceWarning(
                    kind=WarningKind.SIDECAR_AT_RISK,
                    message=f"{f.relative_to(root).as_posix()} {risk}",
                    paths=[f],
                ))
        elif is_unrecognized(f):
            unrecognized[f.suffix.lower()].append(f)

    for suffix in sorted(unrecognized):
        paths = unrecognized[suffix]
        where = f"in {suffix}" if suffix else "with no extension"
        warnings.append(ComplianceWarning(
            kind=WarningKind.UNRECOGNIZED_FORMAT,
            message=f"{_count(len(paths), 'file')} {where}: "
                    "not in a durable format, and not UTF-8 text",
            paths=paths,
        ))

    if unscanned:
        warnings.append(ComplianceWarning(
            kind=WarningKind.NOT_INSPECTED,
            message=f"{_count(len(unscanned), 'directory', 'directories')} more than "
                    f"{DEFAULT_FORMAT_SCAN_DEPTH} levels down not inspected: their files "
                    "are not checked or listed (give them a README to make them sources)",
            paths=list(unscanned),
        ))
    return warnings


def _count(n: int, singular: str, plural: Optional[str] = None) -> str:
    return f"{n} {singular if n == 1 else (plural or singular + 's')}"


def is_durable_format(extension: str) -> bool:
    """Check if a file extension is a durable format (with or without leading dot)."""
    ext = extension.lower()
    if not ext.startswith("."):
        ext = "." + ext
    return ext in DURABLE_EXTENSIONS


def _stated(frontmatter: dict, key: str) -> Optional[str]:
    """A frontmatter value as text. YAML reads ``name: 2024`` as a number."""
    value = frontmatter.get(key)
    return None if value is None else str(value)


def _parse_contents(frontmatter: dict) -> Optional[list[dict]]:
    """Parse the contents field from frontmatter into normalized dicts."""
    raw = frontmatter.get("contents")
    if not isinstance(raw, list):
        return None

    entries = []
    for item in raw:
        if isinstance(item, dict) and "path" in item:
            entries.append(item)
    return entries if entries else None


def check_compliance(path: Path) -> ComplianceResult:
    """Check if a directory is longecho-compliant (has README + durable formats)."""
    path = Path(path).resolve()

    if not path.exists():
        return ComplianceResult(compliant=False, path=path, reason="Path does not exist")
    if not path.is_dir():
        return ComplianceResult(compliant=False, path=path, reason="Path is not a directory")
    return assess(path, Tree())


def assess(path: Path, tree: Tree) -> ComplianceResult:
    """``check_compliance`` for a resolved directory, reading through ``tree``."""
    listing = tree.listing(path)
    if listing is None or listing.readme is None:
        return ComplianceResult(
            compliant=False, path=path, reason="No README.md or README.txt found"
        )

    inventory = _take_inventory(path, tree)
    if not inventory.durable:
        return ComplianceResult(
            compliant=False,
            path=path,
            reason="No durable data formats found",
            files=inventory.owned,
            unscanned=inventory.unscanned,
        )

    readme_path = path / listing.readme
    readme = parse_readme(readme_path)

    frontmatter = (readme.frontmatter if readme else None) or {}

    # Name cascade: frontmatter name > # Heading > dirname
    name = _stated(frontmatter, "name") or (readme and readme.title) or path.name
    # Description cascade: frontmatter description > first paragraph
    description = _stated(frontmatter, "description") or (readme and readme.summary) or ""

    site_path = path / "site"
    site = tree.listing(site_path) if "site" in listing.dirs else None
    has_site = site is not None and "index.html" in site.files

    source = EchoSource(
        path=path,
        readme_path=readme_path,
        name=name,
        description=description,
        durable_formats=sorted(inventory.durable),
        has_site=has_site,
        site_path=site_path if has_site else None,
        frontmatter=frontmatter or None,
        contents=_parse_contents(frontmatter),
        files=inventory.owned,
        unscanned=inventory.unscanned,
    )

    return ComplianceResult(
        compliant=True,
        path=path,
        source=source,
        files=inventory.owned,
        unscanned=inventory.unscanned,
    )

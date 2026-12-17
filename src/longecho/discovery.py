"""longecho source discovery -- find and search longecho-compliant directories."""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Optional

from .checker import EchoSource, assess, check_compliance, is_source
from .readme import generator_of, read_text
from .tree import SKIP_DIRECTORIES, Tree, should_skip_directory

__all__ = [
    "LONGECHO_GENERATOR",
    "SKIP_DIRECTORIES",
    "discover_sources",
    "discover_sub_sources",
    "get_source_info",
    "is_longecho_site",
    "matches_query",
    "search_sources",
    "should_skip_directory",
]

# The prefix of the generator stamp longecho writes into each site README.
LONGECHO_GENERATOR = "longecho build"


def discover_sources(
    root: Path,
    max_depth: Optional[int] = None,
    follow_symlinks: bool = False
) -> Iterator[EchoSource]:
    """Find all longecho-compliant directories under a root path."""
    root = Path(root).resolve()
    if not root.is_dir():
        return

    tree = Tree()
    visited: set[str] = set()  # only needed, and only filled, when following links

    def walk(path: str, depth: int) -> Iterator[EchoSource]:
        if follow_symlinks:
            path = os.path.realpath(path)
            if path in visited:
                return
            visited.add(path)
        listing = tree.listing(path)
        if listing is None:
            return
        if listing.readme is not None:
            result = assess(Path(path), tree)
            if result.source:
                yield result.source
        if max_depth is None or depth < max_depth:
            for name in listing.dirs:
                if should_skip_directory(name):
                    continue
                if name in listing.linked and not follow_symlinks:
                    continue
                yield from walk(os.path.join(path, name), depth + 1)
        tree.forget(path)

    yield from walk(str(root), 0)


def is_longecho_site(path: Path) -> bool:
    """A directory longecho build wrote: a view of the archive, not part of it."""
    generator = generator_of(path)
    return generator is not None and generator.startswith(LONGECHO_GENERATOR)


def discover_sub_sources(
    source: EchoSource, tree: Optional[Tree] = None
) -> list[EchoSource]:
    """The sub-sources of ``source``, in display order.

    Directory entries in ``contents`` curate and order them; entries outside
    the source are skipped (no path traversal). File entries are
    informational, so a ``contents`` that names no directory leaves discovery
    automatic: the nearest sources below this one, however deep, in path
    order. A source is never its own sub-source, whether through ``path: .``
    or a symlink to itself.
    """
    tree = tree or Tree()
    named = _named_directories(source)
    if named:
        candidates = [
            p for p in named if p.is_relative_to(source.path) and is_source(p, tree)
        ]
    else:
        candidates = list(_nearest_sources(source.path, tree))
    found = (assess(p.resolve(), tree).source for p in candidates)
    shown = {source.path}
    subs = []
    for sub in found:
        # A link can lead to a source found another way too; show it once.
        if sub is not None and sub.path not in shown:
            shown.add(sub.path)
            subs.append(sub)
    return subs


def _nearest_sources(folder: Path, tree: Tree) -> Iterator[Path]:
    """The first source on each path down from ``folder``, in path order.

    The same folders ``discover_sources`` enters, less the views (``site/``
    and earlier ``build --output`` directories). A symbolic link counts if it
    leads straight to a source, but the search never continues through one.
    """
    listing = tree.listing(folder)
    if listing is None:
        return
    for name in listing.dirs:
        if name == "site" or should_skip_directory(name):
            continue
        child = folder / name
        if is_source(child, tree):
            if not is_longecho_site(child):
                yield child
        elif name not in listing.linked:
            yield from _nearest_sources(child, tree)


def _named_directories(source: EchoSource) -> list[Path]:
    """Every directory that ``contents`` names, resolved, in the order listed.

    File entries (informational) and paths that do not resolve, such as a
    symlink loop, are left out. Directories outside the source are kept here
    so that naming one still makes the list curated; the caller skips them.
    """
    named = []
    for entry in source.contents or []:
        entry_path = entry.get("path")
        if not isinstance(entry_path, str):
            continue
        try:
            sub_path = (source.path / entry_path).resolve()
            if sub_path.is_dir():
                named.append(sub_path)
        except (OSError, RuntimeError, ValueError):
            # RuntimeError: a symlink loop before Python 3.13. ValueError: a
            # NUL in the path.
            continue
    return named


def _build_search_text(source: EchoSource) -> str:
    """Build a searchable text blob from a source (name, description, README, frontmatter)."""
    parts = [str(source.name), str(source.description), read_text(source.readme_path) or ""]
    if source.frontmatter:
        parts += [str(v) for v in source.frontmatter.values()]
    return " ".join(parts).lower()


def matches_query(source: EchoSource, query: str) -> bool:
    """Check if a source matches a text query. Case-insensitive substring match."""
    if not query.strip():
        return True
    search_text = _build_search_text(source)
    return query.strip().lower() in search_text


def search_sources(
    root: Path,
    query: str,
    max_depth: Optional[int] = None
) -> Iterator[EchoSource]:
    """Search sources by text. Case-insensitive match against name, description, README, frontmatter."""
    for source in discover_sources(root, max_depth):
        if matches_query(source, query):
            yield source


def get_source_info(path: Path) -> Optional[EchoSource]:
    """Get detailed information about a longecho source, or None if not compliant."""
    result = check_compliance(path)
    return result.source if result.compliant else None

"""One look at a directory tree.

Compliance, ownership, discovery, and the site all ask the same questions of
the same directories: which files are here, which folders, is there a README.
A ``Tree`` answers them from one ``os.scandir`` per directory for as long as
it lives, so a walk over hundreds of thousands of folders lists each of them
once. Make a new one per command; it never notices later changes on disk.
"""

import os
from dataclasses import dataclass
from functools import cached_property
from typing import Optional, Union

from .readme import pick_readme

StrPath = Union[str, "os.PathLike[str]"]

# Directories that never hold a source's own data (dot-prefixed ones are
# always skipped, so only the other names need to be listed here).
SKIP_DIRECTORIES: set[str] = {
    "node_modules", "__pycache__",
    "venv", "env",
    "dist", "build",
    "site-packages",
}


def should_skip_directory(name: str) -> bool:
    """Check if a directory should be skipped during discovery."""
    return name.startswith(".") or name in SKIP_DIRECTORIES or name.endswith(".egg-info")


@dataclass(frozen=True)
class Listing:
    """The visible entries of one directory, sorted by name.

    Hidden entries are left out, and so is anything that is neither a file
    nor a directory (a FIFO, a broken or looping link, an unreadable target).
    """

    files: tuple[str, ...]
    dirs: tuple[str, ...]
    linked: frozenset[str]  # the names in ``dirs`` that are symbolic links

    @cached_property
    def readme(self) -> Optional[str]:
        """The name of this directory's README, if it has one."""
        return pick_readme(self.files)


def _list(path: str) -> Optional[Listing]:
    files: list[str] = []
    dirs: list[str] = []
    linked: set[str] = set()
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_file():
                        files.append(entry.name)
                    elif entry.is_dir():
                        dirs.append(entry.name)
                        if entry.is_symlink():
                            linked.add(entry.name)
                except OSError:
                    continue
    except OSError:
        return None
    return Listing(tuple(sorted(files)), tuple(sorted(dirs)), frozenset(linked))


class Tree:
    """Directory listings, each read from disk at most once."""

    def __init__(self) -> None:
        self._listings: dict[str, Optional[Listing]] = {}

    def listing(self, path: StrPath) -> Optional[Listing]:
        """What is in ``path``, or None if it cannot be read."""
        key = os.fspath(path)
        if key not in self._listings:
            self._listings[key] = _list(key)
        return self._listings[key]

    def forget(self, path: StrPath) -> None:
        """Drop a listing a long walk is done with, to keep memory flat."""
        self._listings.pop(os.fspath(path), None)

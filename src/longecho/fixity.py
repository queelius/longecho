"""Checksums: is an archive still the same bytes it was?

``seal`` writes a ``SHA256SUMS`` file that ``sha256sum -c SHA256SUMS`` can
check on its own; ``verify`` checks every such file in a tree. A folder with
its own ``SHA256SUMS`` is a unit: the folder above lists that one file in
place of everything below it, so checking both covers everything, and a tool
that rewrites one folder leaves exactly one line of the parent out of date.

This is separate from compliance. ``check`` asks whether a stranger could
read the data; nothing here changes that verdict.
"""

import hashlib
import os
import posixpath
import stat
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .checker import SUMS_NAME
from .discovery import is_longecho_site
from .formats import sidecar_base
from .readme import readme_text, split_frontmatter
from .tree import should_skip_directory

_DIGEST_LENGTH = hashlib.sha256().digest_size * 2
_READ_SIZE = 1024 * 1024
_TEMPORARY_NAME = f".{SUMS_NAME}.tmp"

# GNU coreutils escapes these in names, and marks the line with a backslash.
_ESCAPES = {"\\": "\\\\", "\n": "\\n", "\r": "\\r"}
_UNESCAPES = {"\\": "\\", "n": "\n", "r": "\r"}

# The other form GNU writes, with --tag: SHA256 (name) = hex
_TAG_START, _TAG_END = "SHA256 (", ") = "


@dataclass
class SealResult:
    """What ``seal`` did, or why it did nothing."""

    folder: Path
    written: bool = False
    error: Optional[str] = None
    # Relative names, all compared with the list that was there before.
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    listed: int = 0
    dropped: list[str] = field(default_factory=list)  # old lines left out, with --update
    sealed_below: list[str] = field(default_factory=list)  # folders with their own list
    left_out: dict[str, int] = field(default_factory=dict)  # reason: how many


@dataclass
class VerifyReport:
    """How one folder compares with its ``SHA256SUMS``."""

    folder: Path
    unchanged: int = 0
    changed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    malformed: list[str] = field(default_factory=list)  # lines of the list itself
    unlisted: list[str] = field(default_factory=list)  # new since; not a failure

    @property
    def intact(self) -> bool:
        """Whether the list names files, and every one is there and unchanged.

        A list that names nothing proves nothing (``sha256sum -c`` fails on
        one too), so it is not intact.
        """
        problems = self.changed or self.missing or self.unreadable or self.malformed
        return self.unchanged > 0 and not problems

    @property
    def empty(self) -> bool:
        """Whether the list holds no line at all that could be checked."""
        return not (self.unchanged or self.changed or self.missing
                    or self.unreadable or self.malformed)


class _NotAFileError(OSError):
    """A listed name that is now a folder, a pipe, or a device."""


@dataclass
class _Coverage:
    """The files a folder's list should name, and what it leaves out."""

    files: list[str] = field(default_factory=list)
    sealed_below: list[str] = field(default_factory=list)
    left_out: Counter = field(default_factory=Counter)
    unreadable: list[str] = field(default_factory=list)


def _walk(top: Path, coverage: _Coverage) -> Iterator[tuple[str, list[str], list[str]]]:
    """``os.walk`` over the folders longecho looks in, with relative names.

    Links are never followed. Callers may prune the yielded folder list.
    """
    def note(error: OSError) -> None:
        coverage.unreadable.append(_relative(Path(error.filename), top))

    for folder, dirs, files in os.walk(top, onerror=note, followlinks=False):
        kept = []
        for name in sorted(dirs):
            path = os.path.join(folder, name)
            if name.startswith("."):
                coverage.left_out["hidden"] += 1
            elif os.path.islink(path):
                coverage.left_out["symbolic link"] += 1
            elif should_skip_directory(name) and not _holds_list(Path(path)):
                # A sealed folder is checked whatever its name or README says.
                coverage.left_out["tool folder"] += 1
            elif is_longecho_site(Path(path)) and not _holds_list(Path(path)):
                coverage.left_out["site made by longecho build"] += 1
            else:
                kept.append(name)
        dirs[:] = kept
        relative = _relative(Path(folder), top)
        yield ("" if relative == "." else relative), dirs, sorted(files)


def _relative(path: Path, top: Path) -> str:
    return Path(os.path.relpath(path, top)).as_posix()


def _holds_list(folder: Path) -> bool:
    """Whether a folder has a ``SHA256SUMS`` of its own.

    The name is matched exactly, as ``verify`` matches it, so that on a disk
    that ignores letter case a ``sha256sums`` is not taken for one.
    """
    try:
        return SUMS_NAME in os.listdir(folder) and _is_regular(folder / SUMS_NAME)
    except OSError:
        return False


def _cover(top: Path) -> _Coverage:
    coverage = _Coverage()
    for folder, dirs, files in _walk(top, coverage):
        if folder and SUMS_NAME in files and _is_regular(top / folder / SUMS_NAME):
            coverage.sealed_below.append(folder)
            coverage.files.append(posixpath.join(folder, SUMS_NAME))
            dirs.clear()
            continue
        for name in files:
            path = top / folder / name
            if name.startswith("."):
                coverage.left_out["hidden"] += 1
            elif path.is_symlink():
                coverage.left_out["symbolic link"] += 1
            elif not _is_regular(path):
                coverage.left_out["not a regular file"] += 1
            elif _is_spent_sidecar(path):
                coverage.left_out["empty or temporary SQLite file"] += 1
            elif folder or name != SUMS_NAME:
                coverage.files.append(posixpath.join(folder, name))
    coverage.files.sort()
    return coverage


def _is_regular(path: Path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def _is_spent_sidecar(path: Path) -> bool:
    """A SQLite companion file that holds nothing: gone once the database closes."""
    paired = sidecar_base(path)
    if paired is None:
        return False
    base, sidecar = paired
    return sidecar.describe_risk(base.name) is None or os.lstat(path).st_size == 0


def _digest(path: Path) -> str:
    """The SHA-256 of a regular file. Raises OSError for anything else, so a
    list that names a device or a pipe cannot make us read it forever."""
    if not stat.S_ISREG(os.stat(path).st_mode):
        raise _NotAFileError(f"not a regular file: {path}")
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_READ_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _format_line(name: str, digest: str) -> str:
    if name == "-":  # sha256sum -c reads standard input for a bare -
        name = "./-"
    escaped = "".join(_ESCAPES.get(ch, ch) for ch in name)
    return f"{'' if escaped == name else chr(92)}{digest}  {escaped}\n"


def _parse_line(line: str) -> Optional[tuple[str, str]]:
    """(name, digest) from one line of a checksum list, or None.

    Reads both forms GNU ``sha256sum`` writes: ``<hex>  <name>``, and
    ``SHA256 (<name>) = <hex>`` from ``--tag``. A name that leaves the
    folder is refused: a list speaks for its own folder only. So is one
    that ends in a slash or ``/.``, or holds a NUL, which ``sha256sum``
    cannot open as written; refusing them keeps the two in agreement.
    """
    escaped = line.startswith("\\")
    body = line[escaped:]
    if body.startswith(_TAG_START) and _TAG_END in body:
        # The name may hold ") = " itself; the checksum is after the last.
        name, _, digest = body[len(_TAG_START):].rpartition(_TAG_END)
    else:
        digest, rest = body[:_DIGEST_LENGTH], body[_DIGEST_LENGTH:]
        if rest[:2] not in ("  ", " *"):  # " *" marks a file read in binary mode
            return None
        name = rest[2:]
    if len(digest) != _DIGEST_LENGTH or not all(c in "0123456789abcdefABCDEF" for c in digest):
        return None
    parsed = _unescape(name) if escaped else name
    if not parsed or "\0" in parsed:
        return None
    parts = parsed.split("/")
    if posixpath.isabs(parsed) or ".." in parts or parts[-1] in ("", "."):
        return None
    return posixpath.normpath(parsed), digest.lower()  # `find` writes ./a for a


def _unescape(text: str) -> Optional[str]:
    out, chars = [], iter(text)
    for ch in chars:
        if ch == "\\":
            literal = _UNESCAPES.get(next(chars, ""))
            if literal is None:
                return None
            ch = literal
        out.append(ch)
    return "".join(out)


def _read_sums(folder: Path) -> tuple[dict[str, str], list[str]]:
    """The entries of a folder's list, and the lines that are not entries."""
    entries: dict[str, str] = {}
    malformed = []
    text = os.fsdecode((folder / SUMS_NAME).read_bytes())
    for line in text.split("\n"):
        # A list saved on Windows; sha256sum drops the \r too. (A name that
        # ends in one is escaped, so this \r is never part of a name.)
        line = line[:-1] if line.endswith("\r") else line
        if not line or line.startswith("#"):  # sha256sum skips comments too
            continue
        parsed = _parse_line(line)
        # Two lines that disagree about one file cannot both be right.
        if parsed is None or entries.setdefault(*parsed) != parsed[1]:
            malformed.append(line)
    return entries, malformed


def _write_sums(folder: Path, entries: dict[str, str]) -> None:
    """Replace the list in one step, so an interruption leaves the old one."""
    temporary = folder / _TEMPORARY_NAME
    text = "".join(_format_line(name, entries[name]) for name in sorted(entries))
    temporary.unlink(missing_ok=True)  # left by a killed run
    try:
        with open(temporary, "xb") as f:
            f.write(os.fsencode(text))
            f.flush()
            os.fsync(f.fileno())  # on disk before it takes the old list's place
        os.replace(temporary, folder / SUMS_NAME)
        _sync(folder)
    finally:
        temporary.unlink(missing_ok=True)


def _sync(folder: Path) -> None:
    """Make a rename in ``folder`` survive a power cut, where the system allows."""
    try:
        descriptor = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def claimed_by(folder: Path) -> Optional[str]:
    """The tool that keeps this folder's ``SHA256SUMS``, if not longecho.

    A tool claims the list by naming it in its README's ``contents`` and
    signing the README with its ``generator``. A stamp alone is not enough:
    arkiv and the memex exports stamp folders they never wrote a list for.
    Frontmatter that does not parse but mentions the list counts as a claim,
    since there is no telling whose it is.
    """
    text = readme_text(folder) or ""
    frontmatter, _ = split_frontmatter(text)
    if frontmatter is None:
        if text.startswith("---") and SUMS_NAME in text:
            return "unknown: the README's frontmatter does not parse"
        return None
    generator = frontmatter.get("generator")
    contents = frontmatter.get("contents")
    if not generator or str(generator).startswith("longecho") or not isinstance(contents, list):
        return None
    for entry in contents:
        listed = entry.get("path") if isinstance(entry, dict) else None
        if isinstance(listed, str) and posixpath.normpath(listed) == SUMS_NAME:
            return str(generator)
    return None


def seal(path: Path, update: bool = False, force: bool = False) -> SealResult:
    """Write ``SHA256SUMS`` for everything in a folder.

    Sealing a folder again adds files that are new. If a listed file has
    changed or gone, nothing is written unless ``update`` is set, because
    recording damage as the new truth would hide it for good. A list that
    another tool keeps (see ``claimed_by``) is left alone unless ``force``
    is set.
    """
    folder = Path(path).resolve()
    result = SealResult(folder)
    if not folder.is_dir():
        result.error = f"Not a directory: {folder}"
        return result

    sums = folder / SUMS_NAME
    before: dict[str, str] = {}
    if sums.is_symlink() or (sums.exists() and not _is_regular(sums)):
        result.error = f"{SUMS_NAME} is not a regular file; refusing to replace it."
        return result
    # Checked even when the list is gone: the tool may still read one here.
    owner = claimed_by(folder)
    if owner and not force:
        result.error = (
            f"The README says another tool keeps the {SUMS_NAME} here ({owner}). "
            "Run that tool again to renew it, or seal the folder above this one. "
            "Use --force to write it anyway."
        )
        return result
    if sums.exists():
        try:
            before, malformed = _read_sums(folder)
        except OSError as e:
            result.error = f"Cannot read {SUMS_NAME}: {e.strerror}"
            return result
        # Their checksums cannot be compared, so leaving them out could hide
        # damage. Only --update does that, and it names every line it drops.
        if malformed and not update:
            result.error = (
                f"{SUMS_NAME} has {len(malformed)} line(s) longecho cannot read as checksums. "
                "Nothing was written. Use --update to rewrite it without them."
            )
            result.dropped = malformed
            return result
        result.dropped = malformed
        # A list cannot vouch for itself: its checksum changes as it is written.
        for own in (SUMS_NAME, _TEMPORARY_NAME):
            if before.pop(own, None) is not None:
                result.dropped.append(own)

    coverage = _cover(folder)
    result.sealed_below = coverage.sealed_below
    result.left_out = dict(coverage.left_out)

    # A file someone listed stays listed, even one we would leave out (a
    # hidden file, say), unless a list below now names it. Even then the
    # two must agree, or damage from before that list was made would vanish.
    names = set(coverage.files)
    changed_below: list[str] = []
    lists_below: dict[str, dict[str, str]] = {}
    for name in before.keys() - names:
        if not os.path.isfile(folder / name):  # gone, or now a folder or a broken link
            result.missing.append(name)
            continue
        below = next((b for b in coverage.sealed_below if name.startswith(f"{b}/")), None)
        recorded = (
            _recorded_below(folder, below, name[len(below) + 1:], lists_below) if below else None
        )
        if recorded is None:
            names.add(name)
        elif recorded != before[name]:
            changed_below.append(name)

    unreadable = coverage.unreadable
    after: dict[str, str] = {}
    for name in sorted(names):
        try:
            after[name] = _digest(folder / name)
        except OSError:
            unreadable.append(name)
    if unreadable:
        result.error = (
            f"Cannot read {', '.join(sorted(unreadable)[:5])}"
            f"{' and more' if len(unreadable) > 5 else ''}. "
            "Nothing was written, because a list without them would look complete."
        )
        return result

    if not after:
        result.error = f"There is no file here to list. {SUMS_NAME} was not written."
        return result

    result.missing.sort()
    result.added = sorted(after.keys() - before.keys())
    result.changed = sorted(
        changed_below + [n for n in after.keys() & before.keys() if after[n] != before[n]]
    )
    result.listed = len(after)

    if (result.changed or result.missing) and not update:
        result.error = (
            "Files in the list have changed or are gone. Nothing was written. "
            "If you made these changes, seal again with --update. "
            "If you did not, restore the files from a backup first."
        )
        return result
    try:
        _write_sums(folder, after)
    except OSError as e:
        result.error = f"Cannot write {SUMS_NAME}: {e.strerror}"
        return result
    result.written = True
    return result


def _recorded_below(
    folder: Path, below: str, name: str, lists: dict[str, dict[str, str]]
) -> Optional[str]:
    """The checksum that the lists from ``below`` down record for ``name``.

    Follows only the chain those lists vouch for: the list in ``below``,
    then the list in each folder it names a ``SHA256SUMS`` for. A list
    elsewhere on the path (in a hidden folder, say) is not on the chain,
    since nothing checks it. None when no list on the chain names the file.
    ``lists`` caches each folder's entries.
    """
    while True:
        if below not in lists:
            try:
                lists[below] = _read_sums(folder / below)[0]
            except OSError:
                lists[below] = {}
        entries = lists[below]
        if name in entries:
            return entries[name]
        inner = max(
            (listed[: -len(SUMS_NAME) - 1] for listed in entries
             if listed.endswith(f"/{SUMS_NAME}") and name.startswith(listed[: -len(SUMS_NAME)])),
            key=len,
            default=None,
        )
        if inner is None:
            return None
        below, name = f"{below}/{inner}", name[len(inner) + 1:]


def verify(path: Path) -> list[VerifyReport]:
    """Check every ``SHA256SUMS`` in a tree, the folder itself first.

    Besides the lists found by walking the tree, it checks every list that
    a checked list names, even through a link, since that list vouches for
    it. A folder it cannot look inside fails, as it might hold a list.
    Returns one report per list; none means nothing here is sealed.
    """
    top = Path(path).resolve()
    walked = _Coverage()
    queue = [
        top / folder
        for folder, _, files in _walk(top, walked)
        if SUMS_NAME in files and _is_regular(top / folder / SUMS_NAME)
    ]
    reports: list[VerifyReport] = []
    checked: set[Path] = set()
    index = 0
    while index < len(queue):  # grows as lists name lists below them
        folder = queue[index]
        index += 1
        real = folder.resolve()
        if real in checked:
            continue
        checked.add(real)
        report, named = _verify_folder(folder)
        reports.append(report)
        queue.extend(folder / below for below in named)
    for name in walked.unreadable:
        folder = top / name
        if folder.resolve() not in checked:
            reports.append(VerifyReport(folder, unreadable=["."]))
    return reports


def _verify_folder(folder: Path) -> tuple[VerifyReport, list[str]]:
    """How a folder compares with its list, and the folders that list names lists in."""
    report = VerifyReport(folder)
    try:
        entries, report.malformed = _read_sums(folder)
    except OSError:
        report.unreadable.append(SUMS_NAME)
        return report, []
    for name, expected in sorted(entries.items()):
        try:
            if _digest(folder / name) == expected:
                report.unchanged += 1
            else:
                report.changed.append(name)
        except (FileNotFoundError, NotADirectoryError, _NotAFileError):
            report.missing.append(name)
        except OSError:
            report.unreadable.append(name)
    report.unlisted = [n for n in _cover(folder).files if n not in entries]
    named = [n[: -len(SUMS_NAME) - 1] for n in entries if n.endswith(f"/{SUMS_NAME}")]
    return report, named

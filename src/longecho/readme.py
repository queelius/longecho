"""Reading a README: which file it is, its frontmatter, title, and summary."""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING, Optional
from xml.etree.ElementTree import Element

import yaml

if TYPE_CHECKING:
    from markdown import Markdown

# In lookup order: the first one present is the source's README. Any other
# letter case (Readme.md) counts too, after these, so that a directory gets
# the same verdict on a case-sensitive filesystem as on any other.
README_NAMES: tuple[str, ...] = ("README.md", "README.txt", "readme.md", "readme.txt")
_README_LOWER = frozenset(name.lower() for name in README_NAMES)

MAX_README_SUMMARY_LENGTH: int = 500

# How Markdown is read everywhere: here, and for the page in build.py.
MARKDOWN_EXTENSIONS: tuple[str, ...] = ("fenced_code", "tables")


def is_readme_name(name: str) -> bool:
    """Whether a file name is a README, in any letter case."""
    return name.lower() in _README_LOWER


def pick_readme(names: Iterable[str]) -> Optional[str]:
    """The README among these file names, or None."""
    def rank(name: str) -> tuple[int, str]:
        known = name in README_NAMES
        return (README_NAMES.index(name) if known else len(README_NAMES), name)

    return min((n for n in names if is_readme_name(n)), key=rank, default=None)


@dataclass
class Readme:
    """A README parsed into its structured parts."""

    frontmatter: Optional[dict]
    title: Optional[str]
    summary: Optional[str]


def read_text(path: Path) -> Optional[str]:
    """A README's text without any byte-order mark, or None if unreadable.

    Only a regular file is read: opening a named pipe would wait forever.
    """
    try:
        if not path.is_file():
            return None
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


def split_frontmatter(content: str) -> tuple[Optional[dict], str]:
    """Split YAML frontmatter from markdown content.

    Returns (frontmatter dict or None, remaining body).
    """
    if not content.startswith("---"):
        return None, content

    lines = content.split("\n")
    # Find closing ---
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            body = "\n".join(lines[i + 1 :])
            parsed = load_yaml("\n".join(lines[1:i]))
            return (parsed if isinstance(parsed, dict) else None), body

    # No closing delimiter found
    return None, content


def load_yaml(text: str) -> object:
    """Parse YAML a person wrote, or None if it does not parse.

    PyYAML raises a plain ``ValueError`` for text that looks like a date but
    is not one (``2025-13-45``), so that counts as not parsing too.
    """
    try:
        return yaml.safe_load(text)
    except (yaml.YAMLError, ValueError):
        return None


def parse_readme(readme_path: Path) -> Optional[Readme]:
    """Parse a README into frontmatter, title, and summary. Returns None if unreadable."""
    content = read_text(readme_path)
    if content is None:
        return None
    frontmatter, body = split_frontmatter(content)
    outline = _outline(body)
    summary = outline.summary[:MAX_README_SUMMARY_LENGTH] if outline.summary else None
    return Readme(frontmatter=frontmatter, title=outline.title, summary=summary)


def readme_text(folder: Path) -> Optional[str]:
    """The text of a folder's README, or None if it has none that reads."""
    try:
        names = [p.name for p in folder.iterdir() if is_readme_name(p.name) and p.is_file()]
    except OSError:
        return None
    name = pick_readme(names)
    return read_text(folder / name) if name else None


def frontmatter_of(folder: Path) -> dict:
    """The frontmatter of a folder's README; empty if it has none."""
    content = readme_text(folder)
    frontmatter, _ = split_frontmatter(content) if content else (None, "")
    return frontmatter or {}


def generator_of(folder: Path) -> Optional[str]:
    """The ``generator`` stamp in a folder's README frontmatter, if any.

    This is how a tool signs a folder it wrote, and so how longecho knows
    which folders are not its own to overwrite.
    """
    generator = frontmatter_of(folder).get("generator")
    return str(generator) if generator else None


@lru_cache(maxsize=1)
def _markdown() -> "Markdown":
    import markdown

    return markdown.Markdown(extensions=list(MARKDOWN_EXTENSIONS))


def _outline(body: str) -> "_ReadmeOutline":
    """Find the title and summary, rendering no more of the README than needed.

    These are the steps of ``Markdown.convert``, except that the inline
    stage, by far the slowest, runs one top-level block at a time and stops
    once both are found. Parsing all the blocks first means link references
    defined at the end of the file still resolve.
    """
    outline = _ReadmeOutline()
    if not body.strip():
        return outline

    md = _markdown()
    md.reset()
    lines = body.split("\n")
    for preprocessor in md.preprocessors:
        lines = preprocessor.run(lines)
    document = md.parser.parseDocument(lines).getroot()
    assert document is not None  # parseDocument always makes a root element

    opening, closing = f"<{md.doc_tag}>", f"</{md.doc_tag}>"
    for block in list(document):
        root = Element(md.doc_tag)
        root.append(block)
        for treeprocessor in md.treeprocessors:
            replaced = treeprocessor.run(root)
            if replaced is not None:
                root = replaced
        html = md.serializer(root)
        # Markdown.convert drops the wrapping element the same way. It matters
        # when a raw <style> or <script> runs on: its text takes the tags in.
        start, end = html.find(opening), html.rfind(closing)
        if start >= 0 and end >= start:
            html = html[start + len(opening):end]
        for postprocessor in md.postprocessors:
            html = postprocessor.run(html)
        outline.feed(html)
        if outline.title is not None and outline.summary is not None:
            break
    outline.close()
    return outline


class _ReadmeOutline(HTMLParser):
    """Collect the text of the first h1 and of the first paragraph that has text.

    Working from rendered Markdown means comments, raw HTML blocks, badge-only
    paragraphs, setext headings, and inline markup are all handled by the
    parser rather than by line-by-line guesses.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: Optional[str] = None
        self.summary: Optional[str] = None
        self._open: Optional[str] = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag in ("h1", "p") and self._open is None:
            self._open = tag
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        if tag != self._open:
            return
        text = " ".join("".join(self._text).split())
        if text and tag == "h1" and self.title is None:
            self.title = text
        elif text and tag == "p" and self.summary is None:
            self.summary = text
        self._open = None

    def handle_data(self, data: str) -> None:
        if self._open:
            self._text.append(data)

"""longecho site builder -- generates a single-file application from a longecho archive."""

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional
from urllib.parse import quote, unquote, urlsplit

from jinja2 import Environment, PackageLoader, select_autoescape

from . import __version__
from .checker import EchoSource, check_compliance
from .discovery import LONGECHO_GENERATOR, discover_sub_sources, is_longecho_site
from .formats import format_for, is_unrecognized, preview_kind, sidecar_base
from .readme import MARKDOWN_EXTENSIONS, generator_of, read_text, split_frontmatter
from .tree import Tree

# Reported in place of a generator name when a site/ carries no stamp.
UNKNOWN_GENERATOR = "an unknown tool (no longecho generator stamp)"


@dataclass
class BuildResult:
    """Result of a site build operation."""

    success: bool
    output_path: Optional[Path] = None
    sources_count: int = 0
    error: Optional[str] = None


def get_jinja_env() -> Environment:
    """Create Jinja2 environment with templates."""
    return Environment(
        loader=PackageLoader("longecho", "templates"),
        autoescape=select_autoescape(["html", "xml"]),
    )


# Tags Python-Markdown emits, and the attributes each may keep. Anything else
# is dropped (its text kept), and _DROP_WITH_CONTENT loses its text too.
_ALLOWED_TAGS: dict[str, frozenset[str]] = {
    **{tag: frozenset() for tag in (
        "h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "hr", "em", "strong",
        "b", "i", "code", "pre", "blockquote", "ul", "ol", "li", "table",
        "thead", "tbody", "tr", "del", "sup", "sub", "dl", "dt", "dd", "span",
        "div", "abbr", "kbd", "details", "summary",
    )},
    "a": frozenset({"href", "title"}),
    "img": frozenset({"src", "alt", "title"}),
    "th": frozenset({"align"}),
    "td": frozenset({"align"}),
}
_VOID_TAGS = frozenset({"br", "hr", "img"})
# Elements whose content goes with them. Void elements (like ``embed``) have
# no content and no end tag, so they belong only off the allowlist, not here.
_DROP_WITH_CONTENT = frozenset({
    "script", "style", "iframe", "object", "template", "noscript",
    "svg", "math", "textarea", "select", "head", "title",
})
_URL_ATTRS = frozenset({"href", "src"})
_SAFE_SCHEMES = frozenset({"", "http", "https", "mailto", "file"})


def _safe_url(value: str) -> bool:
    """Relative links and a few plain schemes only. Browsers ignore control
    characters and whitespace inside a scheme, so those are removed first."""
    cleaned = "".join(ch for ch in value if ch > " " and ch != "\x7f")
    try:
        scheme = urlsplit(cleaned).scheme
    except ValueError:  # e.g. "http://[", an unterminated IPv6 host
        return False
    return scheme.lower() in _SAFE_SCHEMES


class _Sanitizer(HTMLParser):
    """Re-serialize HTML keeping only allowlisted tags, attributes, and URLs.

    The parser has already decoded entities in attribute values, so a URL
    like ``jav&#97;script:`` is checked as the ``javascript:`` it really is.
    """

    def __init__(self, resolve: Callable[[str], str] = str) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._resolve = resolve  # rewrites each safe URL before it is written
        self._dropping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag in _DROP_WITH_CONTENT:
            self._dropping += 1
            return
        if self._dropping or tag not in _ALLOWED_TAGS:
            return
        kept = []
        for name, value in attrs:
            if name not in _ALLOWED_TAGS[tag] or value is None:
                continue
            if name in _URL_ATTRS:
                if not _safe_url(value):
                    continue
                value = self._resolve(value)
            kept.append(f' {name}="{escape(value, quote=True)}"')
        self.out.append(f"<{tag}{''.join(kept)}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag in _DROP_WITH_CONTENT:
            self._dropping -= 1

    def handle_endtag(self, tag: str) -> None:
        if tag in _DROP_WITH_CONTENT:
            self._dropping = max(0, self._dropping - 1)
            return
        if not self._dropping and tag in _ALLOWED_TAGS and tag not in _VOID_TAGS:
            self.out.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if not self._dropping:
            self.out.append(escape(data, quote=False))


def _sanitize_html(html: str, resolve: Callable[[str], str] = str) -> str:
    """Keep the formatting of rendered Markdown, drop anything that can run."""
    sanitizer = _Sanitizer(resolve)
    sanitizer.feed(html)
    sanitizer.close()
    return "".join(sanitizer.out)


def markdown_to_html(content: str, resolve: Callable[[str], str] = str) -> str:
    """Convert markdown to sanitized HTML, passing each URL through ``resolve``."""
    import markdown

    html: str = markdown.markdown(content, extensions=list(MARKDOWN_EXTENSIONS))
    return _sanitize_html(html, resolve)


def _link(target: Path, output_path: Path, root: Path) -> str:
    """The href that reaches ``target`` from the page at ``output_path/index.html``.

    When both the site and the target live inside the archive, links are
    relative and percent-encoded (``../photos/a%20b.png``), so the archive can
    move as a whole and no filename can turn into a URL scheme, query, or
    fragment. Otherwise (a site written outside the archive, or a symlinked
    source that lives elsewhere) the link is an absolute ``file://`` URI,
    since no relative path survives moving either one.
    """
    root = root.resolve()
    if output_path.resolve().is_relative_to(root) and target.resolve().is_relative_to(root):
        try:
            relative = Path(os.path.relpath(target, output_path)).as_posix()
            return quote(os.fsencode(relative))  # bytes, since a name may not be UTF-8
        except ValueError:  # different drives on Windows
            pass
    return target.resolve().as_uri()


def _readme_url(url: str, folder: Path, output_path: Path, root: Path) -> str:
    """A URL from ``folder``'s README, as the page must write it.

    A README links relative to its own folder, but the page lives somewhere
    else. Only links that reach a real file in the archive, or in the
    README's own source, are rewritten. Web addresses, fragments, broken
    links, and links to anywhere else are left as written, so the page
    never spells out where other files on this computer are.
    """
    parts = urlsplit(url)
    if parts.scheme or parts.netloc or not parts.path:
        return url
    target = folder / unquote(parts.path)
    try:
        if not target.exists():
            return url
        reached = target.resolve()
    except (OSError, ValueError):
        return url
    if not (reached.is_relative_to(root.resolve()) or reached.is_relative_to(folder.resolve())):
        return url
    suffix = f"?{parts.query}" if parts.query else ""
    return _link(target, output_path, root) + suffix + (f"#{parts.fragment}" if parts.fragment else "")


def _get_data_files(
    source: EchoSource, output_path: Path, root: Optional[Path] = None
) -> list[dict]:
    """List every file this source owns, for the SFA's "Data Files" section.

    Ownership (see ``EchoSource.files``) already stops at nested sources,
    ``site/``, and the scan depth. Files outside the format list are listed
    too; ``warns`` marks the ones that ``check`` warns about (neither in a
    durable format nor UTF-8 text), so the page applies no rule of its own.
    SQLite sidecars are left out: they belong to their database. ``preview``
    names the inline element a browser can show the file with, if any.
    """
    files: list[dict] = []
    root = root or source.path

    for item in source.files:
        if sidecar_base(item) is not None:
            continue
        files.append({
            "name": item.relative_to(source.path).as_posix(),
            "path": _link(item, output_path, root),
            "durable": format_for(item) is not None,
            "warns": is_unrecognized(item),
            "preview": preview_kind(item),
        })

    return sorted(files, key=lambda x: x["name"])


def _is_foreign_site(output_path: Path) -> tuple[bool, str]:
    """Check if output_path contains a site that longecho did not generate.

    Only an empty directory, or one whose README.md frontmatter carries a
    ``generator`` starting with "longecho build", may be overwritten without
    an explicit force. Anything else (another tool's stamp, or a viewer with
    no stamp at all) belongs to someone else.

    Returns (is_foreign, generator_identifier).
    """
    if output_path.is_dir() and not any(output_path.iterdir()):
        return False, ""
    generator = generator_of(output_path)
    if not generator:
        return True, UNKNOWN_GENERATOR
    return not is_longecho_site(output_path), generator


def _relative_name(path: Path, base: Path) -> str:
    """How a reader standing in ``base`` would name ``path``."""
    return path.relative_to(base).as_posix() if path.is_relative_to(base) else str(path)


def _get_guide(
    source: EchoSource, children: list[EchoSource], output_path: Path, root: Path
) -> list[dict]:
    """The entries of ``contents``, in order, as links with their descriptions.

    This is the producer's own guide to the folder. Children are left out
    because they appear as sources, under their own names; so is the page
    being written, and anything missing or outside the source.
    """
    shown = {child.path for child in children} | {output_path, output_path / "index.html"}
    guide = []
    for entry in source.contents or []:
        name, description = entry.get("path"), entry.get("description")
        if not isinstance(name, str):
            continue
        try:
            target = (source.path / name).resolve()
            present = target.exists()
        except (OSError, RuntimeError, ValueError):  # a symlink loop, a NUL
            continue
        if not present or target in shown or source.path not in target.parents:
            continue
        guide.append({
            "name": name,
            "path": _link(target, output_path, root),
            "description": "" if description is None else str(description),
        })
    return guide


_JSON_SCALARS = (str, int, float, bool, type(None))


def make_json_safe(obj: object) -> object:
    """Recursively convert YAML values that JSON cannot hold.

    ``yaml.safe_load`` can produce dates (as values or as keys), sets, and
    bytes (``!!binary``). Dates become ISO strings, sets become sorted lists,
    keys JSON cannot hold become strings, and any other value becomes its
    ``str``, so one unusual README never stops a build or a query.
    """
    if isinstance(obj, dict):
        return {_json_key(k): make_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [make_json_safe(v) for v in obj]
    if isinstance(obj, (set, frozenset)):
        return sorted((make_json_safe(v) for v in obj), key=str)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, _JSON_SCALARS):
        return obj
    return str(obj)


def _json_key(key: object) -> str:
    """The string JSON would use for this key. Keys must all be strings
    because the site's ``tojson`` sorts them, and ``3 < "b"`` is an error."""
    if isinstance(key, str):
        return key
    safe = make_json_safe(key)
    return safe if isinstance(safe, str) else json.dumps(safe)


def _source_to_json(
    source: EchoSource,
    output_path: Path,
    root: Optional[Path] = None,
    ancestors: tuple[Path, ...] = (),
    tree: Optional[Tree] = None,
) -> dict:
    """Convert an EchoSource to a JSON-serializable dict for the SFA, recursively.

    A child that is one of its own ancestors (a symlink pointing back up the
    tree) is left out, so every path through the tree ends.
    """
    tree = tree or Tree()
    root = root or source.path
    lineage = (*ancestors, source.path)
    children = [c for c in discover_sub_sources(source, tree) if c.path not in lineage]

    # The frontmatter is shown as metadata, so only the body is rendered.
    _, readme_body = split_frontmatter(read_text(source.readme_path) or "")

    # Link to the source's own site/index.html if it has one. The root
    # source's site is the page being written, so it never links to itself.
    site_url = None
    if source.site_path and source.site_path.resolve() != output_path.resolve():
        site_url = _link(source.site_path / "index.html", output_path, root)

    return {
        "name": source.name,
        "location": _relative_name(source.path, ancestors[-1]) if ancestors else "",
        "description": source.description,
        "durable_formats": source.durable_formats,
        "frontmatter": make_json_safe(source.frontmatter or {}),
        "readme_html": markdown_to_html(
            readme_body, lambda url: _readme_url(url, source.path, output_path, root)
        ),
        "guide": _get_guide(source, children, output_path.resolve(), root),
        "collections": [c.to_json() for c in source.collections],
        "data_files": _get_data_files(source, output_path, root),
        "site_url": site_url,
        "children": [
            _source_to_json(c, output_path, root, lineage, tree) for c in children
        ],
    }


def _generate_site_readme(
    name: str,
    sources: list[EchoSource],
    output_path: Path,
) -> None:
    """Generate a longecho-compliant README.md for the site/ directory."""
    import yaml

    source_names = ", ".join(s.name for s in sources)
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

    frontmatter = {
        "name": f"{name} Site",
        "description": "Static site generated from longecho archive",
        "generator": f"{LONGECHO_GENERATOR} v{__version__}",
        "datetime": now,
        "contents": [
            {"path": "index.html", "description": "Single-file browsable archive"},
        ],
    }
    fm_yaml = yaml.dump(frontmatter, default_flow_style=False, sort_keys=False)

    content = f"---\n{fm_yaml}---\n\nGenerated by longecho from {len(sources)} source(s): {source_names}.\nOpen index.html in any browser to explore.\n"
    _write_page(output_path / "README.md", content)


def _write_page(path: Path, text: str) -> None:
    """Write one file of the site, replacing what is there in one step.

    The old file is replaced, never written through: if it was a link to a
    file in the archive, that file is left as it was. Characters from names
    that are not UTF-8 are written as escapes.
    """
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.unlink(missing_ok=True)
    try:
        with open(temporary, "x", encoding="utf-8", errors="backslashreplace") as f:
            f.write(text)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _count_sources(data: list[dict]) -> int:
    """Count all sources including nested children."""
    total = len(data)
    for s in data:
        total += _count_sources(s.get("children", []))
    return total


def build_site(
    path: Path,
    output: Optional[Path] = None,
    force: bool = False,
) -> BuildResult:
    """Build a single-file application for a longecho archive.

    If ``output`` already contains a site generated by another tool
    (detected via its README frontmatter ``generator`` field), the build
    fails unless ``force=True``. This protects tool-generated viewers
    (e.g. ctk, chartfold) from being silently clobbered.
    """
    path = Path(path).resolve()

    if not path.exists():
        return BuildResult(success=False, error=f"Path does not exist: {path}")

    if not path.is_dir():
        return BuildResult(success=False, error=f"Path is not a directory: {path}")

    result = check_compliance(path)
    if not result.compliant or not result.source:
        return BuildResult(
            success=False,
            error=f"Not a longecho archive: {result.reason}"
        )

    root_source = result.source
    # Pre-compute top-level children for the site README (cheap, sourced
    # from check_compliance cache; _source_to_json will walk again).
    top_level_children = discover_sub_sources(root_source)

    output_path = Path(output).resolve() if output else path / "site"

    # Writing index.html and README.md into the archive itself, or into a
    # directory that contains it, would replace a README someone wrote.
    # Resolved, so a site/ symlinked back to the archive counts too.
    if path.is_relative_to(output_path.resolve()):
        return BuildResult(
            success=False,
            error=(
                f"Refusing to write the site into {output_path}: it is the archive "
                f"or contains it, and its README.md would be overwritten. "
                f"Choose an --output inside the archive (the default is site/) or elsewhere."
            ),
        )

    # Protect foreign-generated sites from accidental overwrite
    if output_path.exists() and not force:
        is_foreign, gen = _is_foreign_site(output_path)
        if is_foreign:
            return BuildResult(
                success=False,
                error=(
                    f"Output directory already contains a site generated by "
                    f"{gen if gen == UNKNOWN_GENERATOR else repr(gen)}. "
                    f"Use --force to overwrite, or choose a different --output path."
                ),
            )

    output_path.mkdir(parents=True, exist_ok=True)

    # Render the root source itself as a full JSON object (README, data
    # files, metadata, and recursively nested children). This unifies the
    # home view with the detail view: every view in the SFA is the detail
    # view of some source, and the home view is the root's detail view.
    root_data = _source_to_json(root_source, output_path)

    env = get_jinja_env()
    template = env.get_template("sfa.html")
    html = template.render(
        name=root_source.name,
        description=root_source.description,
        root_data=root_data,
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
    )

    _write_page(output_path / "index.html", html)

    _generate_site_readme(root_source.name, top_level_children, output_path)

    return BuildResult(
        success=True,
        output_path=output_path,
        sources_count=_count_sources(root_data.get("children", [])),
    )

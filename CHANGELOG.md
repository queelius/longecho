# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.7.0] - 2026-12-17

Tried on two real llm-memex exports (3,407 and 130 conversations) under one
hand-written README, and on a tree of 3,026 sources. The changes below come
from what that showed.

### Added
- `longecho seal` writes `SHA256SUMS`, a SHA-256 checksum for every file in a
  folder at any depth, in the format `sha256sum` writes, so
  `sha256sum -c SHA256SUMS` checks it with no longecho installed.
  `longecho verify` checks every `SHA256SUMS` in a tree and exits `1` if
  anything changed or is missing; files new since the seal are named but are
  not a failure. A folder that has its own `SHA256SUMS` (such as an
  llm-memex export) is listed in its parent as that one file. Sealing again
  adds new files but writes nothing if a listed file changed or is gone,
  until you pass `--update`. A list another tool keeps (its README lists
  `SHA256SUMS` in `contents` under that tool's `generator`, as llm-memex
  does) is refused without `--force`. Lists written by `sha256sum --tag`
  or saved with Windows line breaks are read too. Checksums never
  affect compliance. Python API: `longecho.seal()` and `longecho.verify()`.
- A `schema.yaml` data dictionary, in the shape arkiv writes, is read
  loosely and shown: collections in `check --verbose`, a `collections` list
  in `query --json`, and a table of fields per collection in the site.
  Nothing in it is required or validated, and any other shape is ignored.
  Python API: `EchoSource.collections`.
- The site shows `contents` file entries first, under "What is here", with
  their descriptions and links. They still do not change which sources the
  site shows.
- `check -v` now means `--verbose`, like `-V`. `longecho -v` before a command
  still prints the version.
- Tests run in CI on Python 3.9, 3.11, and 3.13, plus a job with the lowest
  version of every dependency, along with ruff and mypy.

### Changed
- **Behavior change:** `build` finds sub-sources at any depth below a folder
  without a README. An llm-memex export keeps its arkiv records in
  `data/arkiv/`, under a `data/` folder with no README; `query` listed that
  source but the site left it out, with its files. With no curation the site
  now shows exactly the sources `query` finds, less the views (`site/` and
  anything an earlier `build` wrote).
- **Behavior change:** a folder with a README but no durable data is not a
  source, so its files now stay with the source above it. Before, a README
  beside a lone `.docx` made the file belong to no source at all: it was
  neither listed nor warned about anywhere.
- **Behavior change:** a README in any letter case (`Readme.md`,
  `README.TXT`) counts, on every filesystem. The verdict used to depend on
  whether the filesystem ignores case.
- The site groups each source's files by folder, folded when there are more
  than 30, and each sub-source card shows its path, so two sources with the
  same name can be told apart.
- `query` is several times faster on large trees. Over 187,594 folders it
  used 17 to 26 seconds of CPU time instead of 77 to 86, and `query --json`
  24 to 42 instead of 87 to 92 (two alternating runs each). Each folder is
  listed once per command, and a README is rendered only until its title and
  first paragraph are found (the result is the same for all 3,498 READMEs
  tested).
- The Markdown dependency floor is now 3.3. The old floor, 3.0, could not be
  imported with current setuptools.

### Fixed
- A README's YAML frontmatter was printed as a block of plain text above the
  README in the site. Only the body is rendered now; the frontmatter is
  shown as metadata, as before.
- Relative links inside a README pointed at the wrong place in the site
  (they resolved against `site/`); they now reach the file they name.
  Links to files outside the archive are left as written, so the page never
  holds a local path.
- A frontmatter date that does not exist (`date: 2025-13-45`) crashed
  `check`, `query`, and `build`. That frontmatter is now ignored, like any
  other YAML that does not parse.
- A README starting with a byte-order mark had its frontmatter ignored and
  shown as the description.
- A file name that is not valid UTF-8 crashed `check --verbose` and
  `query --json`. It is printed with the odd byte escaped (`caf\udce9.json`),
  and the site links to it correctly.
- Frontmatter lists and mappings showed in the site as `[object Object]`.
- `name: 2024` in frontmatter (a number to YAML) crashed `build`.
- If `site/index.html` was a link to a file in the archive, `build` wrote
  the page into that file, replacing it. The site's files are now written
  to a temporary file and renamed, so a link is replaced and its target is
  left as it was.
- A folder whose name is not valid UTF-8 crashed `build`.

## [0.6.1] - 2026-10-25

Fixes from an independent code review of 0.6.0.

### Fixed
- `build` no longer recurses forever, or crashes, when `contents` lists the
  directory itself (`path: .`) or a symlink loop, or when a symlink points
  back up the tree. A source never appears as its own sub-source.
- `build` refuses a `site/` that is a symlink to the archive, even with
  `--force`; it used to overwrite the archive's own README.
- One malformed link in a README (such as `http://[`) no longer stops the
  whole build; the link is dropped and the text kept.
- A bare `<embed>` in a README no longer hides everything after it.
- Frontmatter with a YAML set, a binary value, a date used as a key, or
  keys of mixed types no longer crashes `build` or `query --json`. Every key
  becomes the string JSON would use.
- `check`, `query`, and `build` no longer crash on a README, or a
  subdirectory, behind a symlink into a directory they may not search.
- `query --table` no longer crashes, or styles text, when the path contains
  Rich markup such as `[/bold]`.
- A short file ending in a cut-off UTF-8 character now counts as binary and
  is warned about.

### Changed
- File entries in `contents` are now purely informational, as documented: a
  `contents` that names no directory leaves sub-source discovery automatic.
  Before, listing only files hid every subdirectory from the site. A
  directory entry that is skipped (the directory itself, or a path outside
  it) still makes the list curated.

## [0.6.0] - 2026-10-21

### Added
- A durable format list, `longecho.formats.FORMATS`. Each entry records its
  extensions, media type (plus common aliases such as `audio/x-wav`),
  category, the readers that can open it (standard tool, web browser, text
  editor), and the reason it qualifies under the Library of Congress
  sustainability factors, which are now the written criteria for the list.
  `DURABLE_EXTENSIONS` and `DURABLE_FORMAT_CATEGORIES` are derived from it and
  keep working. `is_durable_mimetype()` answers for tools that record media
  types (any case, parameters allowed).
- New durable formats: `.pdf`, `.epub`, `.eml`, `.mbox`, `.svg`, `.tif`,
  `.tiff`, `.wav`, `.flac`, `.mp3`, `.ogg`, `.opus`, `.mp4`, `.webm`, with new
  Mail, Audio, and Video categories. A directory holding only one of these
  plus a README is now compliant.
- Compliance warnings, which never change the verdict or exit code:
  `ComplianceResult.warnings` and `EchoSource.warnings` list
  `ComplianceWarning(kind, message, paths)` for files that are neither in a
  durable format nor UTF-8 text (grouped by extension), SQLite databases with
  a non-empty `-wal` or `-journal` sidecar, and directories more than two
  levels down that nothing inspected. Telling text from binary reads the
  first 4 KB of a file whose extension is not on the list; that is the only
  place longecho reads inside a data file, and warnings are computed only
  when something asks for them, so `query` without `--json` reads no file
  contents. `check` prints warnings (`--verbose` names the files);
  `query --json` includes them when present.
- `check --verbose` shows which readers can open the source's own files.
- `longecho formats` shows each format's readers and reason;
  `longecho formats --json` prints the list as data.
- `EchoSource.files`: every file a source owns, durable or not.
- Inline previews in the generated site for images, audio, and video that
  browsers play, using the browser's own elements (lazy-loaded).

### Changed
- **Behavior change:** durable files inside `site/` or tool folders
  (`node_modules`, `venv`, `dist`, and the like) no longer make a directory
  compliant. A viewer is not the data. Durable files in nested sources still
  count.
- **Behavior change:** lowercase `readme.md` and `readme.txt` no longer count
  as their own data file, the same as `README.md` always has.
- The generated site lists every file a source owns (within two levels,
  minus SQLite sidecars), marking the ones `check` warns about, instead of
  only the durable ones.
- README HTML in the site is sanitized by an allowlist (an `HTMLParser` that
  keeps known tags, attributes, and URL schemes) instead of regular
  expressions.
- The degradation ladder is one table that pairs each kind of reader with
  the formats it can open, with a new "standard tools" rung. It replaces the
  separate format ladder of the early essays.
- The top-level README is the archive's "start here" note; the spec now says
  so and describes what it should contain. `START_HERE.txt` from the early
  essays is retired.
- `longecho spec` fits 80 columns and covers warnings and the description
  cascade.
- `should_skip_directory` and `SKIP_DIRECTORIES` live in `checker.py`
  (still importable from `discovery`).

### Fixed
- Links in the generated site were computed relative to the archive root,
  but the page lives in `site/`, so every "Data Files" link and every "Open
  interactive viewer" link pointed into `site/` and returned not found.
  Links are now relative to the page and percent-encoded, so names with
  spaces, `#`, `?`, `%`, or a colon work and can never become a URL scheme.
  A site written outside the archive, or a source that is a symlink to
  somewhere else, links by absolute `file://` URI.
- An entity-encoded `javascript:` link in a README (`jav&#97;script:`) got
  past the old sanitizer.
- `longecho build --output` pointing at the archive itself, or at a
  directory containing it, overwrote that directory's README. It is now
  refused, with or without `--force`.
- Building twice into the same custom `--output` inside the archive turned
  the first build into a sub-source of the second.
- Filenames and README text containing Rich markup such as `[red]` were
  rendered as styles by the CLI, and unbalanced markup crashed `check`.
  They are now printed literally.

## [0.5.0] - 2026-10-19

### Changed
- **Behavior change:** `longecho build` now overwrites a non-empty `site/`
  only when its `README.md` carries a `generator` starting with
  "longecho build". A `site/` with another tool's stamp, a README without
  one, or no README at all (for example a memex HTML viewer) is left alone
  unless you pass `--force`. Previously only sites with a foreign stamp were
  protected, so unstamped viewers were silently overwritten.
- README titles and descriptions are read from the parsed Markdown instead
  of a line scan. Descriptions no longer start with HTML comments, raw HTML
  blocks, or badge markup; lists such as a table of contents no longer count
  as the first paragraph; setext headings count as titles; inline markup
  becomes plain text. This renders each README, so `query` over a large tree
  is slower (0.8s to 2.0s for 269 sources in testing).
- The version now lives only in `src/longecho/__init__.py`; `pyproject.toml`
  reads it through `[tool.hatch.version]`.

### Fixed
- `longecho build --output` pointing at an existing file is refused instead
  of crashing.

### Added
- Documentation site at https://queelius.github.io/longecho/ (Material for
  MkDocs, deployed from `main`), and a `Documentation` project URL.
- `.gz` and `.tgz` accepted as durable archive formats. Gzip has shipped with
  every mainstream OS since 1992 and decodes without special tooling.
  Compound extensions like `.jsonl.gz`, `.csv.gz`, and `.tar.gz` qualify via
  their terminal `.gz` suffix.
- Compliance smoke tests for `.jsonl.gz` and `.tar.gz` pin the behavior and
  document the contract (there is no separate `.tar.gz` entry; the `.gz`
  suffix is what earns durability).

### Changed
- README durable-formats section clarifies that gzipped files qualify via
  terminal `.gz`, covering `.jsonl.gz`, `.csv.gz`, `.tar.gz`, etc.

## [0.4.0] - 2026-04-09

### Added
- Foreign site overwrite protection: `longecho build` refuses to overwrite a
  `site/` whose `README.md` `generator` field is not longecho's own. New
  `--force` / `-f` flag to bypass the check. Protects tool-generated viewers
  (ctk, chartfold, etc.) from being silently clobbered.
- The archive root is now rendered as a full detail view on the home page
  of the generated SFA. Root-level README content, data files, and metadata
  are visible where they were previously hidden. Home view and detail view
  share a single rendering path.
- `TestSiteLink`, `TestRecursiveDataFiles`, `TestIsForeignSite`,
  `TestForeignSiteProtection`, `TestRootSourceRendering`,
  `TestModuleEntryPoint` test classes (22 new tests).
- `CHANGELOG.md` (this file).

### Changed
- `_get_data_files` walks the source tree recursively up to
  `DEFAULT_FORMAT_SCAN_DEPTH`, stopping at nested sub-sources and `site/`
  directories. Data files in subdirectories like `data/raw/*.jsonl` now
  appear in the SFA when they belong to the source being rendered.
- SFA JSON: the per-source `formats` key is renamed to `durable_formats`
  for consistency with the Python data model. **This is a breaking change
  for anyone reading the SFA JSON directly.** Internal consumers (the SFA
  JavaScript) have been updated.
- `Readme` dataclass no longer carries a `body` field. It was unused
  externally and only held a transient copy of the parsed body.
  **Breaking change for anyone importing `Readme` and accessing `.body`.**
- `--depth` help text clarified to specify filesystem depth.
- README `contents` field documentation clarified: directory entries control
  build curation and ordering; file entries are informational metadata and
  do not affect build structure.
- Ecosystem section mentions personal toolkits (ctk, btk, ebk, mtk) as
  illustrative examples distinct from the tagged `longecho-ecosystem`
  members.
- CLAUDE.md updated with new design decisions (site overwrite protection,
  data file scoping) and the `__main__.py` entry point.

### Fixed
- Root archive's own data files and README content were never displayed in
  the generated SFA (pre-existing gap, now fixed by rendering the root as
  a full source).
- `_get_data_files` previously only globbed the source's top-level
  directory, missing files detected by `detect_durable_formats` at deeper
  levels.

## [0.3.0] - 2026-02-18

### Added
- First publication to PyPI.
- `longecho spec` command prints the specification summary.
- `longecho build` generates a single-file application (SFA) with all
  content, CSS, and JavaScript inlined. Works from `file://` with no
  server or external dependencies.
- Recursive SFA navigation with breadcrumb for unlimited nesting depth.
- Source-level site linking: when a source has its own `site/index.html`,
  the archive SFA surfaces an "Open interactive viewer" link.
- `.html` and `.htm` added to the durable formats list.
- `python -m longecho` entry point via `__main__.py`.
- `LICENSE` (MIT).

### Changed
- `DURABLE_FORMAT_CATEGORIES` dict is the single source of truth for
  format categorization. `DURABLE_EXTENSIONS` and all display and spec
  commands derive from it.
- Text search is plain substring matching (no special query syntax).
  Structured queries go through `--json | jq`.
- `EchoSource` no longer carries a non-durable `formats` field. Only
  `durable_formats` remains.
- `detect_formats` renamed to `detect_durable_formats`. Filters during
  the walk rather than after.
- `split_frontmatter` made internal (`_split_frontmatter`).
- `longecho query --json` output uses relative paths instead of absolute.
- All CLI commands default their path argument to the current directory.
- The generated `site/` directory is longecho-compliant itself, with its
  own self-describing `README.md`.

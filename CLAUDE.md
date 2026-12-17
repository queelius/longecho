# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

longecho is both a philosophy and a tool for durable personal archives. A directory is longecho-compliant if it has a README.md/README.txt + data in durable formats. The CLI validates compliance, queries archives, builds single-file browsable sites, and seals archives with `SHA256SUMS` checksums.

**Status:** Alpha. v0.6.1 on PyPI (`pip install longecho`); 0.7.0 work (seal/verify, schema.yaml, one-walk tree) is under `[Unreleased]`. Design: `docs/superpowers/specs/2026-12-17-archive-of-archives-design.md`. The version lives only in `src/longecho/__init__.py`; pyproject reads it via `[tool.hatch.version]`.

## Commands

```bash
longecho check ~/path              # Is this directory longecho-compliant?
longecho query ~/                  # Find/search/filter sources across the tree
longecho query ~/ --search "term"  # Text search across names, descriptions, READMEs
longecho query ~/ --json           # JSON output (pipe to jq for structured queries)
longecho build ~/archive           # Generate single-file static site
longecho seal ~/archive            # Write SHA256SUMS (sha256sum format)
longecho verify ~/archive          # Check every SHA256SUMS in the tree
longecho spec                      # Print specification summary
longecho formats                   # Durable formats with readers and reasons (--json for the registry)
```

Other flags: `check --verbose`/`-v`/`-V`, `query --depth N` (0 = root only) and `--table`, `build --output PATH`, `--force`/`-f`, `--open`, `seal --update`/`-u` and `--force`/`-f`, `verify --json`.

## Development

```bash
pip install -e ".[dev]"
pytest tests/ -v                                        # run all tests
pytest tests/test_discovery.py::TestMatchesQuery -v     # run single test class
pytest tests/ -k "test_builds_basic"                    # run by name pattern
pytest tests/ --cov=src/longecho --cov-report=term-missing  # coverage
mypy src/longecho/
ruff check src/ tests/

pip install -e ".[docs]"        # mkdocs-material
mkdocs serve                    # preview docs locally
mkdocs build --strict           # what CI runs; must pass with zero warnings
```

Tests are split by module (`test_formats.py`, `test_checker.py`, `test_discovery.py`, `test_build.py`, `test_cli.py`, `test_fixity.py`, `test_schema.py`, `test_tree.py`) plus `test_readme.py` for frontmatter/README parsing. `test_tree.py` holds the invariants: each directory listed once per walk, and (on random trees) `build` shows exactly the sources `query` finds, less views. `.github/workflows/ci.yml` runs pytest on 3.9/3.11/3.13, a lowest-dependency job (`uv pip install --resolution lowest-direct`), ruff, and mypy. `test_formats.py` also fails if README.md or docs/spec.md omits an extension the registry has. Fixtures in `conftest.py` create durable files with `.touch()`, which works because compliance checks presence, not content.

## Documentation Site

Material for MkDocs, published at https://queelius.github.io/longecho/. `.github/workflows/docs.yml` runs `mkdocs build --strict` and deploys to GitHub Pages on **every push to `main`**, so a broken internal link or a page missing from `nav` turns CI red and blocks the deploy.

- `mkdocs.yml` lists five pages explicitly in `nav`: `index.md` (the philosophy, ethos-forward), `quickstart.md`, `spec.md` (canonical reference), `cli.md`, `ecosystem.md`.
- `exclude_docs` keeps `docs/ideas/` (parked proposals, e.g. `schema-yaml-awareness.md`) and `docs/superpowers/` (design specs and plans) in the repo but out of the published site.
- Link between pages by bare filename (`[Specification](spec.md)`); cross-page `#anchor` links are fragile under `--strict`.
- The same rules are written in several places: `README.md`, `docs/spec.md`, `docs/cli.md`, the `longecho spec` output (generated from code), and `CHANGELOG.md`. When compliance rules, formats, or CLI flags change, update all of them.
- Docs vocabulary matches the shipped CLI: "longecho-compliant", the `contents` field, commands `check`/`query`/`build`/`seal`/`verify`/`spec`/`formats`. Older blog posts use "ECHO-compliant", `manifest.yaml`, and `discover`/`search`/`serve`; those are historical and should not appear in the docs.
- The ecosystem page lists tools by the live `longecho-ecosystem` GitHub topic (`gh api repos/queelius/<repo> --jq .topics`), not from memory.
- Prose avoids em-dashes (the author's voice rule; a hook rejects them).

## Architecture

Eleven files in `src/longecho/`, each with a clear responsibility:

- **formats.py**: The durable format registry. `FORMATS` is the single source of truth: a tuple of `Format(extensions, mimetype, category, readers, rationale, sidecars)`, judged against `DURABILITY_CRITERIA` (the Library of Congress sustainability factors). `Reader` is the degradation-ladder rung that opens a format. `DURABLE_EXTENSIONS`, `DURABLE_FORMAT_CATEGORIES`, `DURABLE_MIMETYPES`/`is_durable_mimetype` (canonical type plus `mimetype_aliases`), `format_for`, `preview_kind` (site previews), `reads_as_text`, `is_unrecognized` (the single "warn about this file" rule, used by checker and build), and `sidecar_base` (SQLite `-wal`/`-journal`/`-shm`) are all derived. To add a format, add one entry with its reason, then add the extension to the README and spec tables (a test enforces this).
- **tree.py**: `Tree` caches one `os.scandir` per directory as a `Listing(files, dirs, linked)` (visible entries only, sorted; `readme` is a cached property). Every walk in a command shares one `Tree`, so each directory is listed once; `discover_sources` calls `forget()` as it leaves a folder to keep memory flat. Also `SKIP_DIRECTORIES` and `should_skip_directory`.
- **readme.py**: README reading. `README_NAMES` lookup order, `is_readme_name`/`pick_readme` (any letter case, usual spellings first), `read_text` (`utf-8-sig`, so a BOM never hides frontmatter), `split_frontmatter`, `load_yaml` (catches `ValueError` too: PyYAML raises it for `2025-13-45`), `parse_readme`, and `generator_of(folder)` (a folder's README `generator` stamp, used by `build` and `seal` to tell whose folder it is). Title and summary come from `_outline`: it runs Markdown's preprocessors and block parser on the whole document, then the tree processors one top-level block at a time, stopping once both are found. Same answer as rendering everything (checked on 3,498 real READMEs), at a fraction of the cost. The `Markdown` instance is cached and `reset()` per call.
- **schema.py**: Loose reader for a `schema.yaml` data dictionary in arkiv's SPEC 1.4 shape (collection-keyed: `description`, `uri`, `record_count`, `fields`, `metadata_keys`). `read_schema(folder) -> list[Collection]`; `Collection.to_json()` omits unstated parts. Wrong types are ignored, values and examples are cut to `MAX_VALUE_LENGTH`, anything else describes nothing. Never affects compliance.
- **checker.py**: Core data model (`EchoSource`, `ComplianceResult`, `ComplianceWarning`, `WarningKind`) and compliance logic. `is_source(path, tree)` is the one "is this a source" rule (a README, and durable data within two levels, not entering `site/` or tool folders); `assess(path, tree)` is `check_compliance` on a shared tree. `_take_inventory` walks a source once: durable suffixes count from nested sources too; `EchoSource.files` keeps only owned files; ownership stops at nested **sources** (`is_source`), so a folder with a README but no durable data stays with its parent, README included; `unscanned` records owned directories below the depth limit that are not sources. `warnings` and `collections` on `EchoSource` are `cached_property`s, so tree walks that never show them never read file contents. `SUMS_NAME` (`SHA256SUMS`) is excluded from data like a README.
- **discovery.py**: Tree-walking (`discover_sources`, one `Tree`, symlinks skipped unless `follow_symlinks`, which tracks real paths so loops end), sub-source discovery for `build` (`discover_sub_sources`: `contents` directory entries if any, else `_nearest_sources`, the first source on each path down at any depth, never continuing through a symlink or into `site/`, skipping `is_longecho_site` folders; each real folder shown once even when a link also leads to it), `LONGECHO_GENERATOR`, and text search (`search_sources`, `matches_query`: name + description + README + frontmatter values, case-insensitive substring).
- **build.py**: SFA (Single-File Application) generation. `_source_to_json` recursively converts sources to JSON: `location` (path relative to the parent source), `guide` (`contents` entries that exist inside the source and are not shown elsewhere, as links with descriptions), `collections`, `data_files`, `site_url`, `children`. Only the README body is rendered (frontmatter is shown as metadata), and `_readme_url` rewrites each relative link that reaches a real file inside the archive (or the README's own source) to work from the page; links elsewhere stay as written, so no local path leaks into the page. `_source_to_json` drops any child that is one of its ancestors (a symlink pointing up the tree), so every build terminates. `_get_data_files` lists `source.files` with `durable`, `warns`, and `preview` flags, dropping SQLite sidecars. `_link` makes every href: percent-encoded from the bytes of the name (so non-UTF-8 names work), relative to the page when page and target are both inside the archive root, else an absolute `file://` URI. `_is_foreign_site` uses `generator_of`; `build_site(..., force=True)` overrides it. `build_site` always refuses an output that is the archive or contains it. `_write_page` writes `index.html` and `README.md` to a temporary file and renames it, so a link in `site/` is replaced, never written through, and names that are not UTF-8 are escaped. README HTML goes through `_Sanitizer`, an `HTMLParser` allowlist of tags, attributes, and URL schemes (no regex), which also applies the URL rewrite.
- **fixity.py**: `seal(path, update, force) -> SealResult` and `verify(path) -> list[VerifyReport]`. `_cover` lists every regular file at any depth, except hidden entries, tool folders, symlinks, `is_longecho_site` folders, and spent SQLite sidecars (`-shm`, empty `-wal`/`-journal`); a subfolder with its own regular `SHA256SUMS` is covered by that one file. Lines are GNU format (`<hex>  <name>`, backslash-escaped names for `\`, `\n`, `\r`; a file named `-` is written `./-`), with no comment line because busybox treats one as a failed file. `_read_sums` also reads `--tag` lines (`SHA256 (name) = hex`) and CRLF; unreadable lines block `seal` until `update`, which reports them in `SealResult.dropped` (`force` never bypasses this; it only overrides another tool's claim). A list naming itself loses that line. `_write_sums` fsyncs the file and the folder. `_parse_line` refuses absolute paths, any `..` segment, and names ending in `/` or `/.` (which `sha256sum` cannot open), so `verify` and `sha256sum -c` agree. Rules: re-seal adds new files; changed or missing listed files block the write until `update`; a name listed before stays listed (even a hidden file) unless the chain of lists from the sealed child down names it (`_recorded_below`: the child's list, then the lists it names; a list in a hidden folder is not on the chain), and if that chain records a different checksum the name counts as changed; a listed name that is no longer a file (folder, broken link, pipe) is missing; any unreadable file blocks the write; no file to list means no list (an empty list fails `verify`, as with `sha256sum -c`); a child list is found by exact name (`_holds_list`, so case-insensitive disks agree with `verify`) and a folder holding one is never skipped as a site or a tool folder; a `SHA256SUMS` that another tool claims (`claimed_by`: the README lists `SHA256SUMS` in `contents` and has a non-longecho `generator`; a stamp alone is not a claim, since arkiv and the memex exports stamp folders they keep no list for) is refused without `force`, even when the list is missing (llm-memex deletes what its list names on re-export); unparsable frontmatter that mentions `SHA256SUMS` counts as a claim; a symlinked list is always refused. Writes go to `.SHA256SUMS.tmp` (opened `xb`) then `os.replace`. `verify` walks with the same exclusions, then also checks every list a checked list names (`x/SHA256SUMS` entries, followed through links, deduplicated by real path), and reports a folder the walk could not list as `unreadable: ["."]`. For each list it reports `changed`/`missing`/`unreadable`/`malformed` (unparsable or self-contradicting lines) and `unlisted` (not a failure); `_digest` refuses non-regular files so a listed FIFO cannot hang it.
- **cli.py**: Typer CLI. `check`/`query`/`build`/`seal`/`verify` default path to `"."`. JSON output goes through `_print_json` (plain `print`, since Rich wraps lines; `_printable` turns lone surrogates from non-UTF-8 names into `\udcXX` escapes, which is also valid JSON). Any untrusted text (paths, README fields, warning messages) goes through `_lit()` (`_printable` + `rich.markup.escape`) or `Text(_printable(...))`, never raw into a markup string. `_print_paths` lists the first `MAX_WARNING_PATHS` paths under a result.
- **templates/sfa.html**: Jinja2 template for the single-file site. Inlines all source data as JSON. JavaScript handles navigation (recursive via `navStack`, cards focusable with Enter), breadcrumbs, and text search (`DOMParser` for README text, so search indexing never loads images). Detail view order: metadata, viewer link, "What is here" (`guide`), README, "Data dictionary" (`collections`, folded), "Sources" (child cards with `location`), "Files" (grouped by folder; folded when more than `OPEN_FILES_LIMIT`; a folded block renders its rows only when first opened). `createFileEntry` flags `warns` files and previews browser-playable media. Works from `file://`.
- **__main__.py**: Tiny module entry point so `python -m longecho` works.

## Data Flow

```
check_compliance(path)  →  ComplianceResult(source: EchoSource)
discover_sources(root)  →  Iterator[EchoSource]   (tree walk)
search_sources(root, q) →  Iterator[EchoSource]   (filtered)
build_site(path)        →  BuildResult             (generates site/index.html)
seal(path)              →  SealResult              (writes SHA256SUMS)
verify(path)            →  list[VerifyReport]      (one per SHA256SUMS found)
```

Build pipeline: `check_compliance` → `discover_sub_sources` (recursive, one shared `Tree`) → `_source_to_json` (recursive, produces `children`) → Jinja2 render → `site/index.html`

## Key Design Decisions

- **Name cascade:** frontmatter `name` > `# Heading` > dirname. Description: frontmatter `description` > first paragraph.
- **`contents` field in frontmatter:** *directory* entries control build curation and ordering. *File* entries are a guide: the site shows them first ("What is here") with descriptions and links, but they do not affect build structure. When `contents` names no directory (absent, empty, or files only), discovery is automatic: the nearest source on each path down, at any depth, in path order. Every file the source owns appears in "Files" either way.
- **One look at the tree:** compliance, ownership, discovery, and the site read from one `Tree` per command, and `is_source` is the only definition of a source. With no curation, `build` shows exactly what `query` finds, less views; `test_tree.py` checks this on random trees.
- **README in any letter case:** `Readme.md` and `README.TXT` count, so the verdict does not depend on the filesystem. Usual spellings win when there are several.
- **Checksums are `SHA256SUMS`, not `FIXITY.sha256`:** the Unix name, and what llm-memex already writes. The design spec explains the rules (nesting, never recording damage silently, leaving another tool's list alone, no comment line). Checksums never affect compliance.
- **No parent overrides:** a source's identity always comes from its own README.
- **`site/` is longecho-compliant:** the generated site directory has its own README plus index.html. It appears in query results.
- **Site overwrite protection:** `longecho build` overwrites a non-empty `site/` only when its `README.md` `generator` starts with "longecho build". Another tool's stamp, a README without one, or no README at all (e.g. a memex HTML viewer) all count as foreign. This protects tool-generated viewers (ctk, chartfold, etc.) from being clobbered. Pass `--force` to override.
- **Data files are source-scoped:** ownership stops at nested sources, so each source's SFA detail view lists only the files it directly owns, not files belonging to sub-sources. Unrecognized files are listed and flagged, never hidden.
- **No format plugins:** durability is a judgment recorded as data with a reason, not a capability. Plugins would make compliance depend on what is installed. Viewing belongs to the browser (previews), each tool's own `site/`, and future LLMs.
- **Warnings never fail:** `ComplianceResult.warnings` (unrecognized formats, SQLite sidecars at risk) never change the verdict or exit code. The WAL check is a size test on the sidecar, so it says "may hold" changes. Files with unknown extensions warn only if `reads_as_text` (first 4 KB is UTF-8 without NUL) says they are binary; that peek is the only content read anywhere, and compliance never uses it.
- **No `START_HERE.txt`:** the top-level README is the start-here note. The early essays' format ladder and reader ladder are merged into one table (docs/index.md, README).
- **Search is plain text:** no special query syntax. Power users use `--json | jq` for structured queries.
- **YAML values JSON cannot hold:** `yaml.safe_load` produces `datetime.date` (as values or keys), sets, and bytes. `make_json_safe()` in build.py converts them (ISO strings, sorted lists, string keys, `str` fallback). Both build and CLI JSON output paths need this.
- **`site/` asymmetry between build and query:** `discover_sub_sources` (build) skips `site/` directories and folders stamped `longecho build` because they're the viewer, not the content. `discover_sources` (query) does NOT skip them, because a tool-generated `site/` is still a legitimate longecho-compliant source that should be discoverable. This is the only intended difference between the two, apart from links: `build` also shows a source that a link inside the archive leads to (once), as 0.6.1 did, while `query` follows links only with `follow_symlinks`.
- **Archives are opaque:** `.zip`, `.gz`, `.tgz` count as durable formats but longecho never reads inside them. A directory containing only an archive plus a README is compliant; the archive is treated as a transport container, not a working format. To work with archive contents, extract first.
- **Compound extensions via terminal suffix:** `Path.suffix` returns only the last extension, so `conversations.jsonl.gz` qualifies via `.gz` (not `.jsonl.gz`). This is intentional and tested. Consequence: a source's `durable_formats` list lumps all `*.gz` files under `.gz` regardless of their underlying type.

## Ecosystem

Part of the `longecho-ecosystem` (GitHub topic). Tagged (check live with `gh search repos --owner queelius --topic longecho-ecosystem`): arkiv, chartfold, jot, llm-memex, pagevault, repoindex. The other `*-memex` archives (book, bookmark, mail, photo) export arkiv directories but are not tagged. `posthumous` is adjacent (same local-first stack) but not tagged.

Unreleased work sits under `[Unreleased]` in CHANGELOG.md; on release, bump `__version__` in `src/longecho/__init__.py` and the status line above.

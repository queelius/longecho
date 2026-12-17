# The arkiv / longecho boundary

**Status:** agreed direction, 2026-10-19. This is the contract both projects hold to. When either side changes something listed here, update this file and arkiv's `SPEC.md` (section 4) together.

## Two axes

arkiv's SPEC (section 4.1) already states it: arkiv addresses complexity (many silos, one queryable format), longecho addresses time (still readable when every current tool is gone). They meet at one place: **a directory with a README.**

## Who owns what

| Concern | Owner | Notes |
|---|---|---|
| Producing a compliant archive directory (README frontmatter, `schema.yaml`, JSONL, `media/`) | arkiv | One producer function that every exporter calls, so compliance is guaranteed, not hand-assembled per tool. |
| The `schema.yaml` shape | arkiv | Normative in arkiv `SPEC.md` 1.4. |
| Packing bundles (`.zip`, `.tar.gz`) | arkiv | A bundle is transport, not a source (see below). |
| Universal fallback viewer | arkiv | Lives in arkiv; longecho's site links to viewers, never becomes one. |
| The definition of compliance and of durable formats | longecho | The `FORMATS` registry in `src/longecho/formats.py`; `DURABLE_FORMAT_CATEGORIES` is derived from it. |
| Discovery and search across a tree of archives | longecho | `longecho query`. |
| The archive-of-archives site | longecho | `longecho build`, fractal: links to each source's own `site/`. |
| Fixity (bit-rot detection) | longecho | `SHA256SUMS`, written by `longecho seal`, verifiable with `sha256sum -c` alone (from 0.7.0). |

## The shared contract

1. **The unit of work is a directory.** A `.zip` or `.tar.gz` bundle counts as a durable file, but longecho never reads inside it, so a bundle on its own is not a source. Exporters that want longecho to see an archive write the directory form, or put the bundle in a directory with a README.
2. **README frontmatter keys.** `name`, `description`, `datetime`, `generator`, `contents`. arkiv adds `arkiv_format`. All optional; unknown keys are preserved. Name cascade: frontmatter `name`, then the first level-one heading, then the directory name. Description cascade: frontmatter `description`, then the first paragraph. A source's identity always comes from its own README, never a parent's.
3. **`contents` means different things to each tool, by design.** Directory entries: longecho uses them to curate and order sub-sources in `build`. File entries: arkiv uses them as its import list and order; longecho treats them as information for readers only. Neither tool reinterprets the other's meaning.
4. **The `site/` generator convention.** Any tool that writes a viewer into `site/` also writes `site/README.md` with `generator: <tool> <version>`. From longecho 0.5.0, `longecho build` overwrites a non-empty `site/` only when that stamp starts with `longecho build`; any other `site/`, stamped or not, needs `--force`.
5. **`schema.yaml` is optional and read loosely by longecho.** From 0.7.0 longecho displays it (collections, counts, field types, descriptions, values) in `check --verbose`, `query --json`, and the site, reading arkiv's SPEC 1.4 shape. It is never required for compliance, never validated, and a shape longecho does not recognize is ignored, not an error.
6. **Durable formats.** longecho's list is the definition, kept as one registry (`longecho.formats.FORMATS`) where each entry has extensions, a media type, the readers that open it, and the reason it qualifies. arkiv does not copy the list. Its tests check that every mimetype its `media/` guidance recommends passes `longecho.formats.is_durable_mimetype` (which accepts common aliases such as `audio/x-wav`), or read the same data from `longecho formats --json`. Since 0.6.0 the list includes `.pdf`, `.epub`, `.eml`, `.mbox`, `.svg`, `.tif`/`.tiff`, `.wav`, `.flac`, `.mp3`, `.ogg`, `.opus`, `.mp4`, and `.webm`.
7. **Dependency direction.** Neither project requires the other at runtime. A test-only dependency is fine: arkiv's tests may assert that its output passes `longecho.check_compliance(path).compliant` and, from 0.6.0, that `.warnings` is empty (no unrecognized formats, no SQLite sidecar at risk).
8. **Files longecho may add to an archive.** `SHA256SUMS` at an archive root (from `seal`) and `site/` (from `build`). arkiv should not treat these as collections and should not delete them when re-exporting into the same directory. The name was `FIXITY.sha256` while this was planned; it is `SHA256SUMS` because that is the long-standing Unix name and llm-memex already writes it. **To do in arkiv before 0.5.0 ships:** its `release/0.5.0` branch still says `FIXITY.sha256` (SPEC 1.2 and 4.4 item 8, `bundle.py` `_FIXITY_NAME`, `archive.py` docstrings, tests). A re-export that keeps a stale `SHA256SUMS` is expected: `longecho verify` will report the changed files, and `longecho seal --update` renews the list.

## Known divergence to resolve (arkiv's side)

As of 2026-10-19, six memex exporters write `schema.yaml` in two incompatible shapes:

- Collection-keyed, arkiv's documented shape (`<collection>: {record_count, metadata_keys}`): llm-memex, photo-memex, health-memex.
- Kind-keyed (`{scheme, counts, kinds: {<kind>: {description, uri, fields}}}`): mail-memex, book-memex, bookmark-memex.

arkiv decides the canonical shape; longecho's display waits for that decision (see `schema-yaml-awareness.md`).

**Update 2026-12-17:** arkiv chose the collection-keyed shape (SPEC 1.4 on its `release/0.5.0` branch), and longecho 0.7.0 reads it. A kind-keyed file shows nothing, which matches arkiv's own reader.

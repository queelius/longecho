# Specification

This is the canonical reference for what makes a directory longecho-compliant and how the longecho tool reads it. The rules are small enough to hold in your head and stable enough to outlive the tool.

For how to run the commands, see [CLI reference](cli.md). For a gentle walkthrough, see [Quickstart](quickstart.md).

## Compliance

A directory is longecho-compliant if and only if it has both of these:

1. A root `README.md` or `README.txt` explaining what the data is. Any letter case counts (`Readme.md`, `README.TXT`), so a directory gets the same verdict on every filesystem. When there are several, `README.md` wins, then `README.txt`.
2. At least one file in a durable format, no more than two directory levels below that README.

That's it. No special files, no schema, no version numbers.

A few things do not count as data. A README does not, in any letter case, and neither does a `SHA256SUMS` checksum list (see [Checksums](#checksums) below) or a handful of files that describe a code project rather than hold data: `CLAUDE.md`, `CHANGELOG.md`, `pyproject.toml`, `setup.py`, `setup.cfg`, `requirements.txt`, `.gitignore`, `.gitattributes`. Hidden files and folders (names starting with a dot) are skipped. So are `site/`, which is a view of the data rather than the data, and tool folders such as `node_modules`, `__pycache__`, `venv`, `dist`, and `build`. Durable files inside nested sources do count, so an archive whose data lives entirely in its sub-sources is compliant; this is also why a source's reported formats include its children's.

Compliance checks **presence, not validity**. The tool confirms that a README exists and that at least one durable file exists. It does not parse, validate, or otherwise judge the contents of those files. An empty durable file still satisfies the rule: a zero-byte `data.jsonl` counts. Validity is a moving target that depends on tools and intent, while presence is something a future reader can verify with nothing but a file listing.

When a check fails, `longecho check` returns a human-readable reason, not just a boolean: "No README.md or README.txt found" or "No durable data formats found" (the Python API can also report "Path does not exist" and "Path is not a directory"). The reason tells you exactly what to fix.

## Warnings

A check can also return warnings. They point at things a future reader might be unable to open, or might never receive, but they never change the verdict: a compliant directory with warnings is still compliant.

- **Unrecognized formats.** Files the source owns that are neither in a durable format nor UTF-8 text (a `.heic` photo, a `.docx` letter, a compiled program) are counted and grouped by extension. A file with an extension longecho does not know but whose content is UTF-8 text (a `.py` script, a `.tex` paper, a `LICENSE`) does not warn, because a text editor opens it. Text in an older encoding (Latin-1, UTF-16) does warn; converting it to UTF-8 is the durable choice. To tell text from binary, longecho reads the first 4 KB of each such file. This is the only time it reads inside a data file, it happens only when warnings are shown, and it never affects the verdict.
- **Directories not inspected.** longecho looks two levels below a source's README and no further. Directories deeper than that, which are not sources of their own, are named in one warning, because their files are neither checked nor listed in the site. Give such a directory its own README, or keep data closer to the top.
- **SQLite sidecars at risk.** A SQLite database in write-ahead-log mode keeps recent changes in a `-wal` file next to it. Copy the `.db` alone and those changes may be lost. A non-empty `-wal`, or a leftover `-journal` from an interrupted write, raises a warning that says how to fold it back in. The `-shm` file is transient and never warns.

Warnings cover only the files a source owns, so a nested source's warnings show up when you check that source, not its parent. A folder with a README but no durable data is not a source, so its files stay with the source above it and are warned about there; a lone `.docx` beside a README is never silently dropped. `longecho check` prints them once it has found a README; `longecho query --json` includes them for each source that has any.

## Durable formats

A format is durable when a future reader can still open it without the software that wrote it. longecho judges that against the Library of Congress sustainability factors, weighed together rather than as a checklist:

| Factor | The question |
|--------|--------------|
| Disclosure | Is the specification published and open to anyone? |
| Adoption | Is it widely used, so new readers keep being written? |
| Transparency | Can simple tools inspect it, ideally as plain text? |
| Self-documentation | Can a file carry its own descriptive metadata? |
| External dependencies | Does it need a particular program, platform, or service? |
| Impact of patents | Do patents limit who may write a reader? |
| Technical protection | Does DRM or mandatory encryption guard the content? |

These are the formats the current release recognizes:

| Category | Formats |
|----------|---------|
| Structured data | `.db`, `.sqlite`, `.sqlite3`, `.json`, `.jsonl` |
| Documents | `.md`, `.markdown`, `.txt`, `.text`, `.rst`, `.html`, `.htm`, `.pdf`, `.epub` |
| Mail | `.eml`, `.mbox` |
| Tabular / data | `.csv`, `.tsv`, `.xml`, `.yaml`, `.yml` |
| Images | `.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`, `.svg`, `.tif`, `.tiff` |
| Audio | `.wav`, `.flac`, `.mp3`, `.ogg`, `.opus` |
| Video | `.mp4`, `.webm` |
| Archives | `.zip`, `.gz`, `.tgz` |

Each format in the list records three things: its media type, a one-line reason it qualifies, and which readers can open it. A reader is one of three kinds, matching the rungs of the [degradation ladder](index.md):

- a **standard tool**: a free program that ships with or is packaged for every mainstream OS, such as `sqlite3`, `unzip`, an image viewer, or a PDF or ebook reader;
- a **web browser**, opening the file directly;
- a **text editor**, reading the file as plain text.

Run `longecho formats` to see every format with its readers and its reason, or `longecho formats --json` for the same list as data. The list is one table in the code, and everything else (this check, the `spec` summary, the site's previews) is derived from it. Adding a format means adding one entry and writing down why it qualifies.

Some formats were left out on purpose. The deciding factor is usually adoption: whether a reader you did not choose can open the file. MP4 is on the list despite its patented codecs because H.264 and AAC are decoded by every browser and OS; HEIC is off because, patents aside, most browsers cannot show it and Windows needs an add-on. The same goes for `.mov`, which phones often record. `.docx` and the other office formats are published standards, but faithful rendering still depends on one vendor's software. Keep such files if you have them, and also keep a copy in a listed format (JPEG or PNG for photos, H.264 MP4 for video, PDF or Markdown for documents) if you want a future reader to be able to open it.

**Terminal-suffix rule.** Format detection looks at the last extension only. A compound name like `conversations.jsonl.gz` or `backup.tar.gz` qualifies via its terminal `.gz`, not via `.jsonl.gz` or `.tar.gz`. The `.tgz` form is the compact tar-gzip spelling and qualifies directly. One consequence: a source's reported `durable_formats` lumps every `*.gz` file under `.gz` regardless of what is inside.

**Archives are opaque.** The presence of a `.zip`, `.gz`, or `.tgz` file satisfies the durable requirement, but longecho never reads inside it. A directory holding only an archive plus a README is compliant, and the archive is treated as a single opaque durable artifact: longecho does not extract, inspect, validate, or index its contents. This matches how archives work everywhere else: they are transport containers, not working formats. To operate on what is inside, extract first and run longecho on the resulting directory.

## The README is the interface

The README is the interface. A human or an LLM can understand any longecho source by reading its README alone. Everything else is optional.

A README may begin with optional YAML frontmatter for structured metadata. With no frontmatter, a README is still perfectly valid: the heading and first paragraph supply the name and description, and the directory name is the final fallback.

The **name cascade** is: frontmatter `name`, then the first level-one (`#`) heading, then the directory name.

The **description cascade** is: frontmatter `description`, then the first paragraph of the README.

Identity always comes from a source's own README. A parent never overrides a child's name or description. This is what keeps fragments legible: pull any subdirectory out of the tree and it still explains itself.

### The top-level README

The README at the top of a whole archive (the root of a drive, or of the folder you would hand to someone) is where a reader with no context starts. There is no separate "start here" file: this README is that file. Write it for someone who has none of your tools and does not know you made them. Say what the archive is, who it belongs to, and how to open each kind of file in it, down to the plainest option. If you would rather not assume the reader knows Markdown, name it `README.txt`. Then test what you wrote: open the plain-text copies in a text editor, run one query with `sqlite3`, open the site straight from the folder. A fallback nobody has tried is a guess.

## The contents field

The `contents` frontmatter field lists what is in a directory. Each entry uses the explicit `path:` form, with an optional `description`. The field plays two roles, and they depend on whether the entry points at a directory or a file.

- **Directory entries** curate and order sub-sources for `longecho build`. Only listed directories become navigable sub-sources, and they appear in the order you list them.
- **File entries** are a guide for the reader. The generated site shows them first, in the order listed, under "What is here", each with its description and a link. They do not change the build structure. Entries that are missing, outside the directory, or already shown as a sub-source are left out of the guide.

When `contents` names no directory (it is absent, empty, or lists only files), sub-source discovery is automatic: the nearest longecho source on each path down from the directory, however deep, in path order. A folder without a README, such as a `data/` folder that holds `data/records/`, does not hide the sources inside it. With no curation, `build` shows exactly the sources `query` finds, less the views (`site/` and anything an earlier `build` wrote). A directory entry for the directory itself (`path: .`) or for a path outside it is skipped, though it still makes the list curated.

## Recursive structure

A longecho source can contain other longecho sources, and the structure is the same at every level. Each directory is a self-describing source with its own README. Archives may nest arbitrarily.

Data files are source-scoped. Each source owns the files it directly contains, durable or not, down to two levels below its README. When the tool gathers a source's files it walks down but stops at any nested source, `site/` directory, or tool directory (such as `node_modules`), so a child's files belong to the child's detail view, not the parent's. Every visible file within that depth belongs to exactly one source.

## The data dictionary (optional)

A source may hold a `schema.yaml` beside its README that describes its records. Each top-level key names a collection. Its value may give a `description`, a `uri` template, a `record_count`, and the fields of a record under `fields` and `metadata_keys`, each with a `type`, a `count`, a `description`, and either a short list of `values` or one `example`. The shape belongs to [arkiv](https://github.com/queelius/arkiv), which defines it in its specification, section 1.4.

longecho shows what it recognizes: `check --verbose` lists the collections, `query --json` includes them as `collections`, and the site shows a table of fields for each. It reads the file loosely. A `schema.yaml` is never required and never validated. A file in any other shape, or one that does not parse, describes nothing, and a value of the wrong type is ignored. Long values are shortened for display. Nothing in a `schema.yaml` affects compliance.

## Checksums

Compliance tells you whether a stranger could read an archive. It cannot tell you whether the bytes are the ones you saved: a disk can rot, a copy can stop halfway, a sync tool can overwrite the wrong file. For that, an archive can carry checksums.

`longecho seal` writes a file named `SHA256SUMS` at the top of a folder. Each line holds the SHA-256 checksum of one file and its path, in exactly the format GNU `sha256sum` writes. So the check needs no longecho at all:

```bash
sha256sum -c SHA256SUMS          # Linux
shasum -a 256 -c SHA256SUMS      # macOS
```

`longecho verify` does the same for every `SHA256SUMS` in a tree, and also names files that are new since the last seal (those are reported, not failures). It also checks every list that a checked list names, even when that folder has since been moved and linked back, and it fails when it finds a folder it cannot look inside, since that folder might hold a list.

longecho reads lists written by other tools too: the `--tag` form (`SHA256 (name) = checksum`), and lines that end in a Windows line break. A line it cannot read as a checksum is never dropped without a word. `seal` refuses to rewrite such a list until you pass `--update`, and then names each line it left out.

GNU `sha256sum` writes a name that holds a newline, a carriage return, or a backslash in an escaped form, and longecho does the same. GNU reads these back. Other programs may not: uutils 0.10, the `sha256sum` in Ubuntu 26.04, reports such lines as improperly formatted, and Perl's `shasum` and BusyBox fail on some of them. Plain names work with all of them. A file named `-` is written as `./-`, since `sha256sum -c` would read a bare `-` from standard input.

What a seal lists:

- Every regular file under the folder, at any depth. Unlike compliance, there is no depth limit.
- Not hidden files or folders, tool folders (such as `node_modules`), symbolic links, or a site that `longecho build` made (it can be made again). A tool folder or a site that holds a `SHA256SUMS` of its own is sealed, so it is checked like any other. `seal` says how many of each it left out.
- Not a SQLite `-shm` file, or a `-wal` or `-journal` file that is empty. A `-wal` that holds data is listed, because the database is incomplete without it.

**Seals nest.** A folder below that has its own `SHA256SUMS` is listed in the parent as that one file instead of everything inside it. Checking the parent proves the child's list is the one that was sealed; checking the child proves its files. When a tool rewrites one folder and renews its list, one line of the parent goes out of date, and `seal --update` at the top records it.

**A list is never quietly rewritten.** Sealing again adds files that are new. If a listed file has changed or is gone, `seal` writes nothing and names the files, because recording damage as the new truth would hide it for good. Pass `--update` when you made the changes. A file someone listed by hand stays listed. When a folder below gets its own list, the parent's entries for files in it are dropped only if that list, or a list it names in turn, records the same checksum; a file that changed in between counts as changed. A listed name that is now a folder or a broken link counts as gone. A list that names itself (as `find . -type f -exec sha256sum {} + > SHA256SUMS` makes) loses that line, since no list can hold its own checksum. If any file cannot be read, nothing is written, since a list without it would look complete. A folder with no file to list gets no list: an empty `SHA256SUMS` proves nothing, so `verify` reports one as a failure, as `sha256sum -c` does.

`--force` only overrides the next rule; it never lets damage through.

**Another tool's list is left alone.** Some tools write their own `SHA256SUMS` and use it to decide which files to replace on their next export; a file added to that list could be deleted then. A tool claims the list by naming `SHA256SUMS` in its README's `contents` and signing the README with a `generator` that is not longecho. For such a folder `seal` refuses to write the list, even when it is missing, unless you pass `--force`. Seal the folder above instead: the tool's list then becomes one line of yours. A `generator` alone is not a claim, since many tools sign folders they keep no list for.

The file has no comment line. GNU `sha256sum` and `shasum` skip one, but BusyBox, common on small devices, reports it as a failed file.

Checksums never affect compliance, and `SHA256SUMS` never counts as data or raises a warning.

## The site convention

`longecho build` emits a single self-contained `site/index.html`: a single-file application with all content, CSS, and JavaScript inlined. README content and metadata are embedded as JSON, and client-side JavaScript handles navigation and search. Actual data files are linked by relative, percent-encoded path so the browser can open or download them; if you write the site outside the archive with `--output`, or a source is a symlink to somewhere else, those links are absolute `file://` URIs instead. Links inside each README are rewritten so that they work from the page: a README's link to `text/index.md` reaches that file, not `site/text/index.md`. Web addresses, in-page anchors, links to files that do not exist, and links to files outside the archive are left as written, so the page never spells out where other files on the computer are. Images, audio, and video that a browser can play are previewed inline with the browser's own elements (lazily, so a large photo folder does not load all at once): no decoders, no generated thumbnails. Which formats preview is derived from the format list. Each source's file list shows the files it owns, minus SQLite sidecars, grouped by folder (folded when there are many), and marks the ones `check` warns about. Each sub-source card shows its path, so two sources with the same name can be told apart. Because everything is inlined or relative, the site works from `file://` with no server.

The generated `site/` directory is itself longecho-compliant: longecho writes it a `README.md` with frontmatter, so it appears in query results like any other source.

The build overwrites a non-empty `site/` only when its `README.md` carries a `generator` field beginning with "longecho build", meaning longecho made it. Any other `site/` (another tool's stamp, or a viewer with no README at all) stops the build, which tells you who owns it. Pass `--force` to overwrite anyway. Tools that write a viewer into `site/` should stamp it with `generator: <tool> <version>`. The build never writes into the archive directory itself or a directory that contains it, `--force` or not, since that would replace a README someone wrote. A directory stamped by an earlier `longecho build --output` is a view, so later builds do not treat it as a sub-source.

# longecho

**A philosophy and a tool for durable personal archives.**

Documentation: [queelius.github.io/longecho](https://queelius.github.io/longecho/)

---

## The Philosophy

Personal data is fragile. Companies shut down. Formats become obsolete. Passwords are forgotten. Hard drives fail.

longecho is a bet that with enough self-description and simple formats, your data can outlive the tools that created it. The name evokes what we're after: your voice, echoing forward through time.

### Core Principles

**1. Self-Describing.** Every data collection must explain itself. A human or LLM finding your data in 50 years, with no context, should be able to understand what they're looking at.

**2. Durable Formats.** Data must be stored in formats that can be read without proprietary software, have multiple implementations, and have proven longevity.

**3. Graceful Degradation.** An archive should remain useful as technology disappears:

| If you have... | You can still... | Because the archive keeps... |
|----------------|------------------|------------------------------|
| Modern LLMs | Have conversations with the archive | Text of every kind, and READMEs that explain it |
| Standard tools | Query databases, unpack bundles, open scans and ebooks | SQLite, ZIP and gzip, TIFF, EPUB |
| A web browser | Navigate a generated site; view images, PDFs, audio, and video | HTML, PDF, JPEG, PNG, SVG, MP3, FLAC, MP4, WebM |
| A file browser | Explore organized directories | A self-describing README in every directory |
| A text editor | Read plain text files | Markdown, plain text, JSON, JSONL, CSV, YAML, email |
| Only fragments | Understand each piece independently | A README in every piece |

Read across, the table is one rule: for each kind of reader, keep at least one copy of what matters in a format that reader can still open. `longecho formats` shows which reader opens each recognized format.

**4. Local-First.** The archive must work entirely offline. Cloud services can sync or backup, but the archive is complete without them.

**5. Trust the Future.** Don't over-engineer. Future humans will be smarter. Future LLMs will be more capable. Focus on preserving content and context, not building complex infrastructure. If you have to choose between a simple format and a "more correct" one, choose simple.

---

## Compliance

A directory is **longecho-compliant** if it has:

1. A `README.md` or `README.txt` at the root explaining what the data is (any letter case, so `Readme.md` counts)
2. Data stored in durable formats, within two levels of that README (files in `site/` or in tool folders such as `node_modules` do not count)

That's it. No special files, no schema, no version numbers.

### Durable Formats

A format is durable when a future reader can open it without the software that wrote it. longecho judges this against the Library of Congress sustainability factors (disclosure, adoption, transparency, self-documentation, external dependencies, impact of patents, technical protection) and records, for every format, its media type, which readers can open it, and why it qualifies.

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

Run `longecho formats` for the readers and the reason behind each one. HEIC and office formats such as `.docx` are left out on purpose; keep a copy in a listed format if you want a future reader to open it.

Gzipped files are recognized by their terminal `.gz` suffix, so `.jsonl.gz`, `.csv.gz`, `.tar.gz`, and similar compounds all qualify. The `.tgz` form is the compact tar-gzip spelling.

Archive formats (`.zip`, `.gz`, `.tgz`) are recognized as durable because their readers are universally available and well-documented. longecho does not traverse into archives. A packed archive is treated as an opaque durable artifact: its presence satisfies the "durable format" requirement, but its contents are not inspected, validated, or indexed by longecho. To work with what is inside, extract first and operate on the resulting directory. This matches how archives are used everywhere else in computing: they are transport containers, not working formats.

`longecho check` also warns, without failing, about what a future reader could lose: files that are neither in a durable format nor UTF-8 text, SQLite databases with changes still in a `-wal` or `-journal` file, and directories too deep for it to inspect. See the [specification](https://queelius.github.io/longecho/spec/) for the details.

---

## The README

The README is the interface. A human or LLM can understand any longecho source by reading its README. Everything else is optional.

The README at the very top of an archive is the "start here" note; there is no separate file for that. Write it for someone with none of your tools: what this is, whose it is, and how to open each kind of file inside, down to the plainest option.

### Frontmatter

READMEs can include optional YAML frontmatter for structured metadata:

```markdown
---
name: Conversation Archive
description: AI conversation history from 2020-2026
author: Alex Towell
datetime: 2026-02-18
origin: Exported from ChatGPT and Claude
contents:
  - path: ctk.db
    description: SQLite database of all conversations
  - path: index.json
    description: Conversation index
---

# Conversation Archive

Six years of AI conversations, exported using ctk.
```

All frontmatter is optional. A README with no frontmatter is perfectly valid: the heading and first paragraph provide name and description, and the directory name is the fallback.

### Fields With Special Behavior

Three fields change how the longecho tool behaves:

| Field | Behavior |
|-------|----------|
| `name` | Used as the source name. Cascade: frontmatter `name` > `# Heading` > directory name |
| `description` | Used as the source description. Cascade: frontmatter `description` > first paragraph |
| `contents` | Lists what's in this directory. The tool uses it for build curation and ordering (see below) |

### All Other Frontmatter

Any valid YAML can go in frontmatter. The tool preserves it, displays it in generated sites, and makes it queryable. Common fields worth including:

- `author`: who created this
- `datetime`: when
- `origin`: where the data came from
- `generator`: what tool produced this
- `tool` / `tool_url`: what program best understands this data

These aren't privileged; they're just commonly useful. Include whatever you think a future reader would find helpful. longecho parses what it recognizes; a human or LLM reads everything.

### A Data Dictionary (Optional)

A folder may also hold a `schema.yaml` that describes its records: each top-level key is a collection, with its `record_count`, a `description`, and its fields. This is the shape [arkiv](https://github.com/queelius/arkiv) writes. When one is present, `check --verbose`, `query --json`, and the generated site show it. longecho reads it loosely. It never requires one, never validates one, and ignores a file in any other shape.

---

## Nesting

A longecho source can contain other longecho sources. The structure is recursive: each level is the same kind of object:

```
my-archive/
├── README.md
├── conversations/
│   ├── README.md
│   ├── chatgpt/
│   │   ├── README.md
│   │   └── data.db
│   └── claude/
│       ├── README.md
│       └── data.jsonl
└── bookmarks/
    ├── README.md
    └── bookmarks.jsonl
```

Every directory is self-describing. If the archive gets fragmented, each piece still explains itself.

A folder with a README but no file in a durable format is not a source. Its files stay with the source above it, so they are listed there, and `check` warns there about any it cannot vouch for.

### The `contents` Field

The `contents` field in frontmatter lists what's in a directory. It serves two purposes: it tells humans and LLMs what's here, and it controls how `longecho build` curates sub-sources.

```yaml
contents:
  - path: conversations/
  - path: bookmarks/
  - path: ctk.db
    description: Combined conversation database
```

Entries always use the explicit `path:` form. Additional fields like `description` are optional and informational.

When `contents` is present, `longecho build` uses it as follows:

- **Directory entries** (`conversations/`, `bookmarks/`) control **curation** and **ordering** of sub-sources. Only listed directories become navigable sub-sources in the build output, and they appear in the order listed.
- **File entries** (`ctk.db`) are a **guide** for the reader. The generated site lists them first, under "What is here", with their descriptions and a link to each. They do not affect build structure.

When `contents` names no directory (it is absent, empty, or lists only files), the tool finds sub-sources by itself: the nearest longecho source on each path down, however deep, in path order. A folder without a README of its own (a `data/` folder holding `data/records/`, say) does not hide the sources inside it. Either way, every file the directory owns (within two levels, outside nested sources) appears in the site's file list, grouped by folder.

Each sub-source is always self-describing. The parent's `contents` field controls which children appear and in what order, but never overrides a child's own name or description.

---

## The `site/` Convention

A `site/` directory provides a static, browsable representation of a source. This is a convenience layer; raw data must still exist alongside it.

Any tool MAY generate a `site/` for its data. `longecho build` generates one for the archive as a whole, but individual tools (the memex archives, chartfold, and so on) can generate their own. The `site/` directory follows the same rules as any longecho source: self-describing via README.md, and its frontmatter `generator` names the tool that made it.

`longecho build` overwrites a non-empty `site/` only when that `generator` starts with `longecho build`, meaning longecho made it. Any other `site/`, including a viewer with no README at all, is left alone unless you pass `--force`.

```
my-archive/
├── README.md
├── conversations/
│   ├── README.md
│   ├── conversations.db
│   └── site/
│       ├── README.md      ← self-describing (generator: ctk)
│       └── index.html     ← ctk's conversation browser
├── bookmarks/
│   └── ...
└── site/
    ├── README.md          ← self-describing (generator: longecho build v0.6.0)
    └── index.html         ← longecho's archive navigator
```

### Composition

The pattern is fractal: a parent SFA links to its children's sites. `longecho build` detects when a source has a `site/` and presents an "Open interactive viewer" link in the archive navigator. This means you can compose archives of archives: `longecho build` at any level produces a working SFA that connects to all the interfaces below it.

### Single-File Application

`longecho build` generates a self-contained `site/index.html`: a single-file application with all content, CSS, and JavaScript inlined, and no external dependencies. Single-file is recommended for all `site/` generators (maximum durability), but not required.

The SFA inlines all README content and metadata as JSON, with client-side JavaScript for navigation between views and search across sources. Actual data files (`.db`, `.json`, `.jsonl`, etc.) are linked by relative path, so the browser can open or download them directly as long as the archive stays together. Links inside each README are rewritten to work from the page, so a README's link to `text/index.md` still reaches that file. Images, audio, and video the browser can play are previewed inline, with the browser's own elements: no decoders, no generated thumbnails. Because everything is inlined or relative, the file works from `file://` with no server.

### Self-Describing Output

The generated `site/` directory is itself longecho-compliant:

```markdown
---
name: My Archive Site
description: Static site generated from longecho archive
generator: longecho build v0.6.0
datetime: 2026-02-18T14:30:00
contents:
  - path: index.html
    description: Single-file browsable archive
---

Generated by longecho from 2 source(s): conversations, bookmarks.
Open index.html in any browser to explore.
```

---

## Checksums

`longecho seal` writes a `SHA256SUMS` file: one SHA-256 checksum for every file under the folder. Later, `longecho verify` reads each file again and reports any that changed or went missing. The file is in the format `sha256sum` writes, so any Linux machine can check it with no longecho installed. On a Mac, `shasum -a 256 -c SHA256SUMS` does the same. One limit: a file name that holds a newline or a backslash is written in GNU's escaped form, which GNU coreutils reads but other programs may not, among them the `sha256sum` in Ubuntu 26.04 (uutils) and macOS `shasum`.

```bash
longecho seal ~/archive                    # write SHA256SUMS
longecho verify ~/archive                  # check every SHA256SUMS in the tree
cd ~/archive && sha256sum -c SHA256SUMS    # the same check, without longecho
```

Seals nest. A folder that has its own `SHA256SUMS` appears in its parent's list as that one file, so checking the parent and then the child covers everything. When a tool rewrites one folder, only one line of the parent goes out of date.

Sealing again adds new files. If a listed file has changed or disappeared, `seal` writes nothing and names the files. Pass `--update` only if you made those changes yourself; if you did not, restore the files from a backup first. A `SHA256SUMS` that another tool keeps is left alone unless you pass `--force`, because that tool may rely on its own list. A tool claims the file by listing it in its README's `contents` and signing the README with its `generator`, as llm-memex does.

Checksums are separate from compliance. `check` asks whether a stranger could read the archive. `verify` asks whether it is still the same bytes.

---

## What longecho Is Not

**Not a schema.** There's no required JSON structure, no mandatory fields beyond a README.

**Not a sync protocol.** It doesn't specify how to merge, replicate, or version data.

**Not a registry.** It doesn't maintain a central list of sources or toolkits.

**Not an orchestrator.** Each tool exports its own data. longecho reads and builds over the outputs but never invokes or manages the tools.

---

## Installation

```bash
pip install longecho
```

## Commands

Every command is a tree walk over the archive structure, with different filters and output modes.

```bash
longecho check ~/my-data/              # Is this compliant?
longecho check ~/my-data/ -v           # Show README, formats, frontmatter, warned files

longecho query ~/                      # Find sources across the tree
longecho query ~/ --search "bookmarks" # Search README text
longecho query ~/ --depth 1            # Control depth
longecho query ~/ --json               # Output as JSON

longecho build ~/my-archive/           # Generate single-file static site
longecho build ~/my-archive/ --open    # Open in browser after build

longecho seal ~/my-archive/            # Write SHA256SUMS
longecho verify ~/my-archive/          # Has anything changed or gone missing?

longecho spec                          # Print specification summary
longecho formats                       # Durable formats: who opens each, and why
longecho formats --json                # The same list as data
```

---

## Ecosystem

Tools that produce longecho-compliant data. Each is self-contained, works without longecho, and is documented in its own repo. Tagged members share the `longecho-ecosystem` GitHub topic.

| Tool | What it manages |
|------|-----------------|
| [arkiv](https://github.com/queelius/arkiv) | Universal personal data format (JSONL to SQL); its directory exports are compliant by construction |
| [llm-memex](https://github.com/queelius/llm-memex) | Conversation knowledge base; `export --format longecho` writes a whole archive folder with its own README, text copies, viewer, and `SHA256SUMS` |
| [chartfold](https://github.com/queelius/chartfold) | Personal health data |
| [repoindex](https://github.com/queelius/repoindex) | Git repo metadata |
| [jot](https://github.com/queelius/jot) | Plaintext journal/notes |
| [pagevault](https://github.com/queelius/pagevault) | Password-protected static content |

The other `*-memex` archives ([book-memex](https://github.com/queelius/book-memex), [bookmark-memex](https://github.com/queelius/bookmark-memex), [mail-memex](https://github.com/queelius/mail-memex), [photo-memex](https://github.com/queelius/photo-memex)) are not tagged, but each exports an arkiv directory, which is a longecho source with no further work. Export directories rather than bare `.zip` bundles: longecho never reads inside an archive file. Names like `ctk` in the examples above are illustrative. The `site/` convention works with any tool that writes durable formats and a self-describing README.

Markdown-based sources (Hugo, Jekyll, Obsidian, etc.) are inherently longecho-compliant.

---

## Development

```bash
pip install -e ".[dev]"
pytest tests/ -v
pytest tests/ --cov=src/longecho --cov-report=term-missing
mypy src/longecho/
ruff check src/ tests/
```

---

*"The archive is not a monument. It is a conversation that outlasts its participants."*

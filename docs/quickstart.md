# Quickstart

In a few minutes you can turn any directory into a durable, self-describing archive: one that a human or an LLM can still read decades from now, with no special software.

## Install

```bash
pip install longecho
```

This installs the current release and gives you the `longecho` command.

## Check a directory

Point `longecho check` at any directory to see whether it is longecho-compliant.

```bash
longecho check ~/some/dir
```

The check verifies exactly two things: a `README.md` or `README.txt` at the root, and at least one file in a durable format.

That's it. No special files, no schema, no version numbers.

!!! note
    `check` confirms the README and durable files are *present*. It does not validate their contents. That is the point: presence is cheap to verify and easy to trust.

## Make it compliant

If the check fails, you are usually one step away. Do two things:

1. Add a `README.md` at the root that says, in plain words, what the data is and where it came from.
2. Keep your data in durable formats: SQLite, JSON, JSONL, Markdown, CSV, plain text, PDF, email files, and common image, audio, and video formats.

If the directory is the top of a whole archive, make its README the note you would want a stranger to find first: what this is, whose it is, and how to open each kind of file inside.

`check` also prints warnings when it sees files that are neither in a durable format nor UTF-8 text, a SQLite database whose latest changes still sit in a `-wal` or `-journal` file beside it, or directories nested too deep for it to look into. Warnings do not fail the check; they tell you what a future reader might not be able to open, or might not get.

See the [Specification](spec.md) for the full format list and the README conventions, including the optional `contents` frontmatter field.

## Build a browsable site

Once a directory is compliant, generate a single-file site for it.

```bash
longecho build ~/some/dir
```

This writes `site/index.html` inside the directory. Open that file directly in a browser:

```bash
xdg-open ~/some/dir/site/index.html   # or just double-click it
```

It works from `file://` with no server and no external dependencies. All content, styles, and navigation are inlined into the one file, so it keeps working even if it is copied to a thumb drive or read fifty years from now.

## Seal it

Once the archive holds what you want to keep, record a checksum for every file in it:

```bash
longecho seal ~/some/dir
```

This writes `SHA256SUMS` at the top of the directory. Months or years later, check that nothing has rotted or gone missing:

```bash
longecho verify ~/some/dir
```

You do not need longecho for that check. From inside the directory, `sha256sum -c SHA256SUMS` does the same on Linux, and `shasum -a 256 -c SHA256SUMS` on a Mac. When you add files, run `seal` again. If you change or remove a file on purpose, `seal` will name it and ask for `--update`, so that damage is never recorded as the new truth.

## Search across an archive

To find sources across a whole tree, use `query` with a search term.

```bash
longecho query ~/ --search "term"
```

For structured output you can pipe into other tools, add `--json`:

```bash
longecho query ~/ --json | jq '.[].name'
```

Search is plain text over names, descriptions, and README bodies. There is no query language to learn; `--json` plus `jq` covers the structured cases.

## Next steps

Read the [Specification](spec.md) for the full contract: what counts as compliant, every durable format, and how the README and `contents` field work. Or step back and read [the philosophy](index.md) behind durable personal archives.

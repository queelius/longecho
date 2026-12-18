# Archive of archives: design for 0.7.0

**Date:** 2026-12-17. **Status:** implemented in the working tree, unreleased.
**Base:** `c80144c` (0.6.1). **Drift check:** `git diff c80144c..HEAD -- src docs/spec.md docs/ideas/arkiv-boundary.md`
**Supersedes:** tasks C1, C4, and the deferred items under C5 in `../plans/2026-10-19-longecho-revival.md`.

## Why now

Two things changed after 0.6.1. llm-memex ships `export --format longecho`, so real longecho archives exist. arkiv settled one `schema.yaml` shape (its SPEC 1.4, on `release/0.5.0`). longecho was then run on two real llm-memex exports (3,407 and 130 conversations) under one hand-written README, and on all of `~/github`. What that showed:

| Found on real data | Cause |
|---|---|
| `query` lists 7 sources, the built site shows 2, and the missing ones' files appear nowhere | `build` looked only at direct children; `data/arkiv` sits under a folder with no README |
| A folder with a README and one `.docx` disappears without a word | Ownership stopped at any README, not at a source |
| 4,190 files in one flat list, with the producer's "start here" notes not shown | File entries in `contents` were never surfaced |
| Two cards both named "llm-memex archive" | Cards did not show the path |
| `query ~/github` took over two minutes (187,594 directories, 3,026 sources) | Each directory was listed up to three times, and every README was fully rendered to find one title and one paragraph |
| One README dated `2025-13-45` crashes `check`, `query`, and `build` | PyYAML raises `ValueError`, not `YAMLError`, for an impossible date |

## The design

### 1. One look at the tree

`tree.Tree` lists each directory once per command. Compliance, ownership, discovery, and the site all read from it. There is one rule for "what is a source" (`checker.is_source`) and one walk that finds them.

**Invariant, tested:** with no curation, the sources `build` shows are the sources `query` finds, minus views (`site/` and anything stamped `longecho build`).

**Ownership rule, now as the spec always said:** ownership stops at nested *sources*. A folder with a README but no durable data is not a source, so its files belong to the source above it, get listed there, and warn there. Every visible file within the scan depth has exactly one owner.

### 2. Checksums: `seal` and `verify`

`longecho seal` writes `SHA256SUMS`. `longecho verify` checks every `SHA256SUMS` in a tree. `sha256sum -c SHA256SUMS` does the same for one folder with no longecho installed, which is the point.

- **Name.** `SHA256SUMS`, not the planned `FIXITY.sha256`. It is the long-standing Unix name and llm-memex already writes it. `FIXITY.sha256` never shipped in longecho.
- **Composition.** A folder that has its own `SHA256SUMS` is a sealed unit. The folder above lists that one file instead of everything below it, so a check of the parent plus a check of the child covers everything, and re-exporting one child makes exactly one line of the parent stale.
- **A list is never quietly rewritten.** Sealing again adds new files. If a listed file changed or is gone, `seal` writes nothing, names the files, and asks for `--update`. Otherwise re-sealing after damage would record the damage as correct.
- **Another tool's list is left alone.** llm-memex deletes the files its own list names when it exports again, so adding a file to that list would get the file deleted. A tool claims a list by naming `SHA256SUMS` in its README's `contents` under its own `generator`, which llm-memex already does; such a list is refused without `--force`. A first draft used the `generator` stamp alone, the rule `build` applies to `site/`, but arkiv and every memex export stamp folders they keep no list for, so sealing one of them twice would have been refused.
- **No comment line in the file.** A `#` stamp would have shown who wrote it. GNU coreutils and Perl's `shasum` skip such a line; busybox reports it as a failed file (tested 2026-12-17). Small devices run busybox, so the file stays plain.
- **What is left out:** hidden files, tool folders, symbolic links, sites `longecho build` made (they can be rebuilt), and SQLite sidecars that hold nothing. `seal` says how many of each. An unreadable file stops the seal, because a list that skips it would look complete.
- **Separate from compliance.** `check` asks whether a stranger could read this. `verify` asks whether it is still the same bytes. Neither affects the other.

**Prior art.** None of the mechanism is new. [BagIt (RFC 8493)](https://www.rfc-editor.org/rfc/rfc8493.html) defines per-bag checksum manifests (`manifest-sha256.txt`) but requires its own layout (`bagit.txt`, `data/`), which would break "no special files". Listing a child's list in the parent is a hash tree. What longecho adds is only a convention: plain `sha256sum` files, placed by the same folder rules as the rest of the tool.

### 3. The site as an entrance

- Sources at any depth appear, and each card shows its path.
- `contents` file entries appear first, linked, with their descriptions. They are the producer's own guide to the folder. They still never change the build structure.
- Files are grouped by folder and stay closed when there are many.
- `schema.yaml`, when present in arkiv's shape, appears as a data dictionary. It is read loosely: anything unrecognized is ignored, nothing is validated, and longecho still never imports arkiv.

### 4. Smaller fixes

README names match in any letter case, so the verdict no longer depends on the filesystem. A byte-order mark no longer hides frontmatter. `check -v` means `--verbose` (top-level `longecho -v` is still the version). Tests, lint, and types run in CI.

## Measured

- **Speed.** `query ~/github` (187,594 folders, 3,026 sources), 0.6.1 and new run alternately, twice, CPU seconds (user + sys): plain 86 and 77 before, 17 and 26 after; `--json` 92 and 87 before, 24 and 42 after. The slower new runs coincided with load from other jobs (load average 18 to 24 against 7 to 10).
- **Same answers.** Title, summary, and frontmatter are identical for all 3,498 READMEs under `~/github`. `query --json` over the same tree gives the same name, description, formats, and frontmatter for every source both versions find. The new version finds 15 more: folders whose README is spelled `README.TXT` or `Readme.md`. Warnings differ for 48 sources. Each difference traces to the ownership rule (files under a README-only folder now warn in the parent), to the new README spellings, or to four files another job wrote between the two runs.
- **Real archives.** Two llm-memex exports under one hand-written README: `build` shows 4 sources where it showed 2, `seal` at the top lists the two exports' own `SHA256SUMS` as one line each, and `sha256sum -c` agrees with `longecho verify` at every level.

## Review

An independent read-only review by Codex (`codex exec -s read-only`) was cut off by OpenAI's content filter before it wrote a report, but its log named twelve problems it had reproduced. All twelve reproduced here too, and each now has a test:

- `seal`: sealing a child after a file in it changed, then sealing the parent, dropped the parent's old entry without comparing it, so the change was never reported. An empty list passed `verify`, and `seal` wrote one for a folder with nothing in it. A name ending in `/` passed `verify` but fails `sha256sum -c`, as can one with `..` inside. A sealed child whose README later gained a `longecho build` stamp was skipped by `verify`. On a disk that ignores letter case, a child's `sha256sums` counted as its list for `seal` but not for `verify`. A list another tool claims could still be created when absent, and a claim in frontmatter that does not parse was missed.
- `build`: a link leading straight to a source showed it twice; a link at `site/index.html` was written through, replacing the file it pointed to (this was already true in 0.6.1); a folder name that is not UTF-8 crashed the site README.
- Reading: a `schema.yaml` that is a named pipe made `check -v`, `query --json`, and `build` wait forever. Only regular files are read now.
- README outline: an inline `<style>` that runs past a blank line gave a different summary from a full render, because each block was serialized inside Markdown's wrapping `<div>`. After the fix, all 3,498 READMEs still match.

A second review, by a Claude Opus reviewer given only the code and the spec, looked at `fixity.py` alone and reproduced nine more problems. Most serious: `--force` skipped the check for lines that are not checksums, and lists with Windows line breaks or in `sha256sum --tag` form were not read, so a damaged file's new checksum could be recorded with no change reported. Also: `verify` did not follow a child list that a parent list names once the child was moved and linked back, or in a folder it could not list; a file could be handed over to a list in a hidden folder that nothing checks; a NUL in a listed name crashed `verify`; a list that names itself could never be renewed; a listed name that had become a folder could not be dropped; a file named `-` was written so that `sha256sum -c` reads standard input; and a sealed folder named like a tool folder (`env`, `dist`) was never checked. All are fixed with tests. Its fuzzer, 400 random sequences of adding, changing, deleting and moving files and sealing at either level (about 7,900 seals), finds no violation after the fixes. One difference from GNU remains on purpose: a name with a NUL byte is reported as unreadable, where GNU checks the name up to the NUL.

CI on GitHub then showed that Ubuntu 26.04 runners ship uutils coreutils 0.10.0 as `sha256sum`. It reads plain names (spaces, a leading space, `./-`) but rejects GNU's escaped lines. The integration test now checks plain names against any `sha256sum` and escaped names only against GNU, and the docs name the limit.

## Not doing

- No recursive `check`. `query --json` already reports warnings for every source.
- No parallel hashing, no caching between runs, no partial verification.
- No opt-in marker to cut the noise of `query ~/`. "No special files" wins.

## Follow-up outside this repo

- **arkiv, done.** The unreleased `release/0.5.0` named `FIXITY.sha256` in `SPEC.md`, `bundle.py`, `archive.py`, and tests. Commit `89fac5e` on that branch renames it to `SHA256SUMS`. The branch has never been pushed. See `../../ideas/arkiv-boundary.md`, item 8.
- **llm-memex, open.** Its `schema.yaml` (`_compute_schema` in `llm_memex/exporters/arkiv_export.py`) breaks arkiv SPEC 2.2 in two ways. It writes `values` as Python text (`str(v)`, so a tag list becomes `('a', 'b')`), and it enumerates arrays and objects too, so up to 20 conversations' full note texts (`notes`, `conversation_notes`) are copied into the data dictionary that longecho shows in sites and in `query --json`. Left alone on 2026-12-17 because an audit was changing llm-memex at the time. The planned fix is arkiv 0.5.0's `write_archive`, which every memex exporter is meant to call. Even under SPEC 2.2, the first note list would still become `example`, so a key that holds the user's own writing should get a `description` and no `example`.

"""Tests for SHA256SUMS: seal and verify."""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from longecho.build import build_site
from longecho.checker import check_compliance
from longecho.cli import app
from longecho.fixity import _parse_line, seal, verify

SUMS = "SHA256SUMS"
runner = CliRunner()


def _is_gnu_sha256sum() -> bool:
    """Ubuntu 25.10 and later ship a different sha256sum (uutils)."""
    try:
        version = subprocess.run(["sha256sum", "--version"], capture_output=True, text=True)
    except OSError:
        return False
    return "GNU coreutils" in version.stdout


GNU_SHA256SUM = _is_gnu_sha256sum()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def listed(folder: Path) -> list[str]:
    """Names in a folder's list, as written."""
    return [line[66:] for line in (folder / SUMS).read_text().splitlines()]


def listed_after_seal(folder: Path) -> list[str]:
    assert seal(folder).written
    return listed(folder)


def only_report(folder: Path):
    reports = verify(folder)
    assert len(reports) == 1
    return reports[0]


@pytest.fixture
def archive(temp_dir):
    """README, a top-level file, and a file four folders down."""
    (temp_dir / "README.md").write_text("# A\n\nAn archive.")
    (temp_dir / "notes.txt").write_text("notes")
    deep = temp_dir / "a" / "b" / "c" / "d"
    deep.mkdir(parents=True)
    (deep / "deep.json").write_text("{}")
    return temp_dir


class TestSeal:
    def test_covers_every_file_at_any_depth(self, archive):
        result = seal(archive)
        assert result.written and result.error is None
        assert listed(archive) == ["README.md", "a/b/c/d/deep.json", "notes.txt"]
        assert result.listed == 3

    def test_lines_are_plain_sha256sum_format(self, archive):
        seal(archive)
        text = (archive / SUMS).read_text()
        assert f"{sha256(b'notes')}  notes.txt\n" in text
        # busybox counts a comment line as a failed file, so there is none.
        assert not any(line.startswith("#") for line in text.splitlines())

    @pytest.mark.skipif(not shutil.which("sha256sum"), reason="needs sha256sum")
    def test_sha256sum_agrees_without_longecho(self, archive):
        (archive / "two words.txt").write_text("x")
        (archive / " leading space.txt").write_text("y")
        (archive / "-").write_text("z")
        seal(archive)
        done = subprocess.run(
            ["sha256sum", "--strict", "-c", SUMS], cwd=archive, capture_output=True
        )
        assert done.returncode == 0, done.stderr

    @pytest.mark.skipif(not GNU_SHA256SUM, reason="needs GNU coreutils")
    def test_gnu_reads_escaped_names(self, archive):
        """GNU's own escaping; other sha256sum programs may not read it."""
        (archive / "line\nbreak.txt").write_text("y")
        (archive / "back\\slash.txt").write_text("z")
        (archive / "carriage\rreturn.txt").write_text("w")
        seal(archive)
        done = subprocess.run(
            ["sha256sum", "--strict", "-c", SUMS], cwd=archive, capture_output=True
        )
        assert done.returncode == 0, done.stderr

    def test_says_what_it_leaves_out(self, archive):
        (archive / ".DS_Store").write_text("x")
        (archive / ".git").mkdir()
        (archive / "node_modules").mkdir()
        (archive / "link.txt").symlink_to("notes.txt")
        (archive / "linked").symlink_to("a")
        result = seal(archive)
        assert result.left_out == {"hidden": 2, "tool folder": 1, "symbolic link": 2}
        assert listed(archive) == ["README.md", "a/b/c/d/deep.json", "notes.txt"]

    def test_a_site_longecho_built_is_left_out_but_another_tools_is_not(self, archive):
        viewer = archive / "a" / "site"
        viewer.mkdir()
        (viewer / "README.md").write_text("---\ngenerator: ctk v2\n---\n")
        (viewer / "index.html").write_text("<html></html>")
        assert build_site(archive).success
        result = seal(archive)
        assert result.left_out == {"site made by longecho build": 1}
        assert "a/site/index.html" in listed(archive)
        assert not any(name.startswith("site/") for name in listed(archive))

    def test_building_again_does_not_break_the_seal(self, archive):
        assert build_site(archive).success
        seal(archive)
        assert build_site(archive).success
        assert only_report(archive).intact

    def test_sqlite_sidecars_count_only_when_they_hold_data(self, archive):
        for name, data in (("x.db", b"db"), ("x.db-wal", b"wal"), ("x.db-shm", b"shm"),
                           ("y.db", b"db"), ("y.db-wal", b"")):
            (archive / name).write_bytes(data)
        result = seal(archive)
        assert result.left_out == {"empty or temporary SQLite file": 2}
        assert {"x.db", "x.db-wal", "y.db"} <= set(listed(archive))

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
    def test_an_unreadable_file_stops_the_seal(self, archive):
        secret = archive / "secret.txt"
        secret.write_text("x")
        secret.chmod(0)
        result = seal(archive)
        assert not result.written and "secret.txt" in result.error
        assert not (archive / SUMS).exists()

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
    def test_an_unreadable_folder_stops_the_seal(self, archive):
        (archive / "a" / "b").chmod(0)
        try:
            result = seal(archive)
        finally:
            (archive / "a" / "b").chmod(0o755)
        assert not result.written and "a/b" in result.error

    def test_an_empty_folder_gets_no_list(self, tmp_path):
        """sha256sum -c fails on an empty list, so we never write one."""
        (tmp_path / ".hidden").write_text("x")
        result = seal(tmp_path)
        assert not result.written and "no file" in result.error
        assert not (tmp_path / SUMS).exists()

    def test_not_a_directory(self, archive):
        assert "Not a directory" in seal(archive / "notes.txt").error

    def test_a_leftover_temporary_link_is_not_written_through(self, archive, tmp_path):
        outside = tmp_path / "outside.txt"
        outside.write_text("keep me")
        (archive / f".{SUMS}.tmp").symlink_to(outside)
        assert seal(archive).written
        assert outside.read_text() == "keep me"


class TestSealingAgain:
    def test_new_files_are_added(self, archive):
        seal(archive)
        (archive / "new.txt").write_text("new")
        result = seal(archive)
        assert result.written and result.added == ["new.txt"]
        assert "new.txt" in listed(archive)

    def test_a_changed_file_is_never_recorded_silently(self, archive):
        seal(archive)
        before = (archive / SUMS).read_bytes()
        (archive / "notes.txt").write_text("damaged")
        result = seal(archive)
        assert not result.written and result.changed == ["notes.txt"]
        assert "--update" in result.error
        assert (archive / SUMS).read_bytes() == before

    def test_a_missing_file_is_never_forgotten_silently(self, archive):
        seal(archive)
        (archive / "notes.txt").unlink()
        result = seal(archive)
        assert not result.written and result.missing == ["notes.txt"]
        assert "notes.txt" in listed(archive)

    def test_update_accepts_both(self, archive):
        seal(archive)
        (archive / "notes.txt").unlink()
        (archive / "README.md").write_text("# B\n\nChanged.")
        result = seal(archive, update=True)
        assert result.written
        assert result.missing == ["notes.txt"] and result.changed == ["README.md"]
        assert only_report(archive).intact

    def test_a_file_someone_else_listed_stays_listed(self, archive):
        """A hand-made list may name files we would leave out."""
        (archive / ".hidden").write_text("h")
        (archive / SUMS).write_text(f"{sha256(b'h')}  ./.hidden\n")
        result = seal(archive)
        assert result.written and ".hidden" in listed(archive)

    def test_lines_that_are_not_checksums_need_update(self, archive):
        (archive / SUMS).write_text("not a checksum\n")
        assert not seal(archive).written
        assert not seal(archive, force=True).written  # force is about owners only
        result = seal(archive, update=True)
        assert result.written and result.dropped == ["not a checksum"]

    @pytest.mark.parametrize("dialect", ["crlf", "tag"])
    def test_damage_is_found_in_lists_written_elsewhere(self, archive, dialect):
        """Lines sha256sum reads must never be dropped unchecked."""
        def line(name, data):
            if dialect == "tag":
                return f"SHA256 ({name}) = {sha256(data)}\n"
            return f"{sha256(data)}  {name}\r\n"
        (archive / SUMS).write_text(line("notes.txt", b"notes") + line("README.md", b"# A\n\nAn archive."))
        assert only_report(archive).unchanged == 2
        (archive / "notes.txt").write_text("damaged")
        assert only_report(archive).changed == ["notes.txt"]
        for flags in ({}, {"force": True}):
            result = seal(archive, **flags)
            assert not result.written and result.changed == ["notes.txt"]

    def test_a_list_that_names_itself(self, archive):
        """What `find . -type f -exec sha256sum {} +` > SHA256SUMS writes."""
        (archive / SUMS).write_text(f"{'0' * 64}  ./SHA256SUMS\n")
        result = seal(archive)
        assert result.written and result.dropped == [SUMS]
        assert only_report(archive).intact

    def test_a_listed_name_that_became_a_folder_is_gone(self, archive):
        seal(archive)
        (archive / "notes.txt").unlink()
        (archive / "notes.txt").mkdir()
        (archive / "notes.txt" / "inner.txt").write_text("x")
        result = seal(archive)
        assert result.missing == ["notes.txt"] and not result.written
        assert seal(archive, update=True).written

    def test_a_file_named_dash(self, archive):
        """sha256sum -c reads standard input for a bare -."""
        (archive / "-").write_text("dash")
        seal(archive)
        assert f"{sha256(b'dash')}  ./-" in (archive / SUMS).read_text()
        assert only_report(archive).intact

    def test_a_linked_list_is_refused(self, archive, tmp_path):
        outside = tmp_path / "sums"
        outside.write_text("")
        (archive / SUMS).symlink_to(outside)
        assert "not a regular file" in seal(archive, update=True, force=True).error
        assert outside.read_text() == ""


class TestAnotherToolsList:
    """llm-memex deletes what its own list names, so we must not add to it."""

    @pytest.fixture
    def exported(self, archive):
        """The shape llm-memex writes: a stamp, and the list named in contents."""
        (archive / "README.md").write_text(
            "---\ngenerator: llm-memex longecho 0.13\n"
            "contents:\n- path: text/index.md\n- path: ./SHA256SUMS\n---\n# A\n"
        )
        (archive / SUMS).write_text(f"{sha256(b'notes')}  notes.txt\n")
        return archive

    def test_is_left_alone(self, exported):
        before = (exported / SUMS).read_bytes()
        result = seal(exported, update=True)
        assert not result.written
        assert "llm-memex longecho 0.13" in result.error and "--force" in result.error
        assert (exported / SUMS).read_bytes() == before

    def test_force_replaces_it(self, exported):
        assert seal(exported, force=True).written
        assert "README.md" in listed(exported)

    def test_a_claimed_list_that_is_gone_is_not_written_either(self, exported):
        """The tool may still read a list here on its next export."""
        (exported / SUMS).unlink()
        assert "--force" in seal(exported).error
        assert not (exported / SUMS).exists()

    def test_frontmatter_that_does_not_parse_but_names_the_list(self, archive):
        (archive / "README.md").write_text(
            "---\ngenerator: tool\ndate: 2025-13-45\ncontents:\n- path: SHA256SUMS\n---\n"
        )
        assert "does not parse" in seal(archive).error

    def test_a_stamp_alone_does_not_claim_the_list(self, archive):
        """arkiv and the memex exports stamp folders they keep no list for."""
        (archive / "README.md").write_text(
            "---\ngenerator: mail-memex 0.4\ncontents:\n- path: email.jsonl\n---\n# A\n"
        )
        assert seal(archive).written
        (archive / "more.txt").write_text("more")
        assert seal(archive).added == ["more.txt"]

    @pytest.mark.parametrize("readme", [
        "---\ncontents:\n- path: SHA256SUMS\n---\n# Hand-written, no generator\n",
        "---\ngenerator: longecho build v0.7\ncontents:\n- path: SHA256SUMS\n---\n",
        "---\ngenerator: tool\ncontents: SHA256SUMS\n---\n",
    ])
    def test_only_another_tools_claim_counts(self, archive, readme):
        (archive / "README.md").write_text(readme)
        assert seal(archive).written
        assert seal(archive).written

    def test_verify_reads_it_like_any_other(self, exported):
        report = only_report(exported)
        assert report.intact and report.unchanged == 1
        assert report.unlisted == ["README.md", "a/b/c/d/deep.json"]

    def test_the_real_export_is_recognized(self, exported):
        from longecho.fixity import claimed_by

        assert claimed_by(exported) == "llm-memex longecho 0.13"


class TestNestedSeals:
    """A folder with its own list is one line in the list above it."""

    @pytest.fixture
    def nested(self, archive):
        child = archive / "chats"
        child.mkdir()
        (child / "README.md").write_text("# Chats\n\nChats.")
        (child / "chats.jsonl").write_text("{}\n")
        assert seal(child).written
        return archive

    def test_the_parent_lists_the_childs_list(self, nested):
        result = seal(nested)
        assert result.sealed_below == ["chats"]
        assert f"chats/{SUMS}" in listed(nested)
        assert not any("chats.jsonl" in name for name in listed(nested))

    def test_verify_checks_both(self, nested):
        seal(nested)
        (nested / "chats" / "chats.jsonl").write_text("damaged")
        parent, child = verify(nested)
        assert parent.folder == nested.resolve() and parent.intact
        assert child.changed == ["chats.jsonl"] and not child.intact

    def test_renewing_a_child_touches_one_line_of_the_parent(self, nested):
        seal(nested)
        (nested / "chats" / "more.jsonl").write_text("{}\n")
        seal(nested / "chats")
        parent, child = verify(nested)
        assert child.intact and parent.changed == [f"chats/{SUMS}"]
        assert seal(nested, update=True).changed == [f"chats/{SUMS}"]
        assert all(r.intact for r in verify(nested))

    def test_a_child_sealed_later_takes_its_files_over(self, archive):
        child = archive / "a"
        seal(archive)
        assert "a/b/c/d/deep.json" in listed(archive)
        seal(child)
        assert all(r.intact for r in verify(archive))
        assert seal(archive).written
        assert listed(archive) == ["README.md", f"a/{SUMS}", "notes.txt"]

    def test_damage_from_before_a_child_was_sealed_is_caught(self, archive):
        """The child's first list records the damage as it finds it; the
        parent's older list must not then be dropped without a word."""
        seal(archive)
        (archive / "a" / "b" / "c" / "d" / "deep.json").write_text("damaged")
        assert seal(archive / "a").written
        result = seal(archive)
        assert not result.written and result.changed == ["a/b/c/d/deep.json"]
        assert seal(archive, update=True).written

    def test_a_grandchild_list_counts_too(self, archive):
        seal(archive)
        seal(archive / "a" / "b" / "c")
        seal(archive / "a")
        assert seal(archive).written
        assert listed(archive) == ["README.md", f"a/{SUMS}", "notes.txt"]

    def test_a_list_nothing_checks_cannot_take_a_file_over(self, archive):
        """Only lists on the chain from the sealed child down count."""
        hidden = archive / "a" / ".cache"
        hidden.mkdir()
        (hidden / "pkg.gz").write_text("pkg")
        (hidden / SUMS).write_text(f"{sha256(b'pkg')}  pkg.gz\n")
        (archive / SUMS).write_text(f"{sha256(b'pkg')}  a/.cache/pkg.gz\n")
        seal(archive / "a")
        assert seal(archive).written
        assert "a/.cache/pkg.gz" in listed(archive)

    def test_a_file_the_child_does_not_list_stays_with_the_parent(self, archive):
        (archive / "a" / ".kept").write_text("k")
        (archive / SUMS).write_text(f"{sha256(b'k')}  a/.kept\n")
        assert seal(archive).written
        seal(archive / "a")
        assert seal(archive).written
        assert "a/.kept" in listed(archive) and f"a/{SUMS}" in listed(archive)

    def test_a_sealed_folder_is_checked_whatever_its_readme_says(self, nested):
        seal(nested)
        (nested / "chats" / "README.md").write_text("---\ngenerator: longecho build v0\n---\n")
        (nested / "chats" / "chats.jsonl").write_text("damaged")
        assert [(r.folder.name, r.intact) for r in verify(nested)] == [
            (nested.name, True), ("chats", False),
        ]

    def test_lists_below_are_found_without_one_at_the_top(self, nested):
        assert [r.folder.name for r in verify(nested)] == ["chats"]


class TestVerify:
    def test_reports_each_kind_of_trouble(self, archive):
        (archive / "gone.txt").write_text("x")
        seal(archive)
        (archive / "gone.txt").unlink()
        (archive / "notes.txt").write_text("damaged")
        (archive / "extra.txt").write_text("new")
        report = only_report(archive)
        assert not report.intact
        assert (report.changed, report.missing) == (["notes.txt"], ["gone.txt"])
        assert report.unlisted == ["extra.txt"] and report.unchanged == 2

    def test_new_files_alone_are_not_a_failure(self, archive):
        seal(archive)
        (archive / "extra.txt").write_text("new")
        report = only_report(archive)
        assert report.intact and report.unlisted == ["extra.txt"]

    def test_nothing_sealed(self, archive):
        assert verify(archive) == []

    def test_an_empty_list_is_not_intact(self, archive):
        (archive / SUMS).write_text("")
        report = only_report(archive)
        assert report.empty and not report.intact
        result = runner.invoke(app, ["verify", str(archive)])
        assert result.exit_code == 1 and "names no files" in result.stdout

    def test_a_listed_pipe_is_not_read(self, archive):
        """No longer a file, so missing, like a folder or a broken link."""
        os.mkfifo(archive / "pipe")
        (archive / "dir").mkdir()
        (archive / "broken").symlink_to("nowhere")
        (archive / SUMS).write_text("".join(f"{'0' * 64}  {n}\n" for n in ("broken", "dir", "pipe")))
        assert only_report(archive).missing == ["broken", "dir", "pipe"]

    def test_a_list_named_by_a_checked_list_is_checked_through_a_link(self, archive, tmp_path):
        """A child moved to another disk and linked back is still vouched for."""
        moved = tmp_path / "other-disk" / "a"
        seal(archive / "a")
        seal(archive)
        moved.parent.mkdir()
        os.rename(archive / "a", moved)
        (archive / "a").symlink_to(moved)
        (moved / "b" / "c" / "d" / "deep.json").write_text("damaged")
        reports = verify(archive)
        assert [(r.folder.name, r.intact) for r in reports] == [(archive.name, True), ("a", False)]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
    def test_a_folder_that_cannot_be_looked_inside_fails(self, archive):
        seal(archive)
        (archive / "a" / "b" / "c").chmod(0o311)  # can enter, cannot list
        try:
            reports = verify(archive)
            shown = runner.invoke(app, ["verify", str(archive)])
        finally:
            (archive / "a" / "b" / "c").chmod(0o755)
        assert [r.unreadable for r in reports if not r.intact] == [["."]]
        assert shown.exit_code == 1 and "cannot look inside this folder" in shown.stdout

    def test_a_folder_with_a_tool_name_is_checked_when_sealed(self, archive):
        data = archive / "env"
        data.mkdir()
        (data / "x.txt").write_text("x")
        seal(data)
        assert f"env/{SUMS}" in listed_after_seal(archive)
        (data / "x.txt").write_text("damaged")
        assert [r.intact for r in verify(archive)] == [True, False]

    def test_lines_that_disagree_are_malformed(self, archive):
        (archive / SUMS).write_text(
            f"{sha256(b'notes')}  notes.txt\n{'0' * 64}  notes.txt\n"
        )
        report = only_report(archive)
        assert not report.intact and len(report.malformed) == 1


class TestParseLine:
    HEX = "ab" * 32

    @pytest.mark.parametrize("line, name", [
        ("{h}  a.txt", "a.txt"),
        ("{h} *a.txt", "a.txt"),           # binary mode
        ("{H}  ./sub/a.txt", "sub/a.txt"),  # upper case, and find's ./
        ("\\{h}  a\\nb\\\\c", "a\nb\\c"),
        ("{h}    two  spaces", "  two  spaces"),
        ("SHA256 (a.txt) = {h}", "a.txt"),               # sha256sum --tag
        ("SHA256 (odd) = name) = {h}", "odd) = name"),
        ("\\SHA256 (new\\nline) = {h}", "new\nline"),
    ])
    def test_accepts_what_sha256sum_writes(self, line, name):
        text = line.replace("{h}", self.HEX).replace("{H}", self.HEX.upper())
        assert _parse_line(text) == (name, self.HEX)

    @pytest.mark.parametrize("line", [
        "", "{h}", "{h}  ", "{h} a.txt", "short  a.txt", "zz{h}  a.txt",
        "{h}  /etc/passwd", "{h}  ../outside", "{h}  a/../../outside", "{h}  .",
        "{h}  a/../b", "{h}  README.md/", "{h}  README.md/.", "{h}  ./", "{h}  nul\0name",
        "SHA256 (a.txt) = short", "SHA256 () = {h}", "MD5 (a.txt) = {h}",
        "\\{h}  bad\\escape", "\\{h}  trailing\\",
    ])
    def test_refuses_everything_else(self, line):
        assert _parse_line(line.replace("{h}", self.HEX)) is None


class TestComplianceIsSeparate:
    def test_the_list_is_not_data_and_never_warns(self, temp_dir):
        (temp_dir / "README.md").write_text("# A\n\nA.")
        seal(temp_dir)
        assert not check_compliance(temp_dir).compliant
        (temp_dir / "a.json").write_text("{}")
        source = check_compliance(temp_dir).source
        assert [f.name for f in source.files] == ["a.json"] and source.warnings == []


class TestCommands:
    def test_seal_then_verify(self, archive):
        sealed = runner.invoke(app, ["seal", str(archive)])
        assert sealed.exit_code == 0 and "3 file(s)" in sealed.stdout
        assert "sha256sum -c SHA256SUMS" in sealed.stdout
        assert runner.invoke(app, ["verify", str(archive)]).exit_code == 0

    def test_damage_fails_and_is_named(self, archive):
        runner.invoke(app, ["seal", str(archive)])
        (archive / "notes.txt").write_text("damaged")
        for command in ("verify", "seal"):
            result = runner.invoke(app, [command, str(archive)])
            assert result.exit_code == 1 and "notes.txt" in result.stdout
        assert runner.invoke(app, ["seal", "--update", str(archive)]).exit_code == 0

    def test_verify_json(self, archive):
        import json

        runner.invoke(app, ["seal", str(archive)])
        (archive / "extra.txt").write_text("new")
        result = runner.invoke(app, ["verify", "--json", str(archive)])
        assert result.exit_code == 0
        assert json.loads(result.stdout) == [{
            "path": ".", "intact": True, "unchanged": 3, "changed": [], "missing": [],
            "unreadable": [], "malformed": [], "unlisted": ["extra.txt"],
        }]

    def test_verify_with_nothing_sealed_fails_and_says_how(self, archive):
        result = runner.invoke(app, ["verify", str(archive)])
        assert result.exit_code == 1 and "longecho seal" in result.stdout

    def test_seal_names_what_it_left_to_others(self, archive):
        child = archive / "a"
        seal(child)
        (archive / ".hidden").write_text("x")
        result = runner.invoke(app, ["seal", str(archive)])
        assert "1 folder(s) below keep their own" in result.stdout
        assert "1 hidden" in result.stdout

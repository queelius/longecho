"""Tests for the shared directory listings, and the rules built on them."""

import os
import random

import pytest

from longecho.build import build_site
from longecho.checker import check_compliance, is_source
from longecho.discovery import discover_sources, discover_sub_sources, is_longecho_site
from longecho.tree import Tree


def make_source(folder, name="S"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "README.md").write_text(f"# {name}\n\n{name}.")
    (folder / "data.json").write_text("{}")
    return folder


class TestListing:
    def test_lists_visible_entries_sorted(self, temp_dir):
        for name in ("b.txt", "a.txt", ".hidden"):
            (temp_dir / name).touch()
        (temp_dir / "dir").mkdir()
        (temp_dir / ".git").mkdir()
        (temp_dir / "link").symlink_to("dir")
        (temp_dir / "dangling").symlink_to("nowhere")
        listing = Tree().listing(temp_dir)
        assert listing.files == ("a.txt", "b.txt")
        assert listing.dirs == ("dir", "link")
        assert listing.linked == {"link"}

    def test_unreadable_is_none(self, temp_dir):
        assert Tree().listing(temp_dir / "missing") is None

    def test_each_directory_is_read_once(self, temp_dir, monkeypatch):
        """The whole point: a walk must not list the same folder twice."""
        make_source(temp_dir)
        make_source(temp_dir / "a")
        make_source(temp_dir / "a" / "b")
        (temp_dir / "x" / "y" / "z").mkdir(parents=True)
        seen = []
        real = os.scandir
        monkeypatch.setattr(os, "scandir", lambda p: seen.append(os.fspath(p)) or real(p))
        assert len(list(discover_sources(temp_dir))) == 3
        assert len(seen) == len(set(seen)) == 6


class TestReadmeLetterCase:
    """The verdict must not depend on the filesystem's case rules."""

    @pytest.mark.parametrize("name", ["Readme.md", "README.TXT", "ReadMe.Md"])
    def test_any_case_counts(self, temp_dir, name):
        (temp_dir / name).write_text("# T\n\nT.")
        (temp_dir / "a.json").write_text("{}")
        result = check_compliance(temp_dir)
        assert result.compliant and result.source.readme_path.name == name
        assert [f.name for f in result.source.files] == ["a.json"]

    def test_the_usual_spelling_wins(self, temp_dir):
        (temp_dir / "README.TXT").write_text("other")
        (temp_dir / "README.md").write_text("# Usual")
        (temp_dir / "a.json").write_text("{}")
        assert check_compliance(temp_dir).source.name == "Usual"


class TestOwnership:
    """Every file belongs to exactly one source."""

    def test_a_folder_that_is_not_a_source_stays_with_its_parent(self, temp_dir):
        make_source(temp_dir)
        letters = temp_dir / "letters"
        letters.mkdir()
        (letters / "README.md").write_text("# Letters\n\nOld letters.")
        (letters / "will.docx").write_bytes(b"PK\x03\x04\x00")
        source = check_compliance(temp_dir).source
        owned = [f.relative_to(source.path).as_posix() for f in source.files]
        assert owned == ["data.json", "letters/README.md", "letters/will.docx"]
        assert [w.paths[0].name for w in source.warnings] == ["will.docx"]

    def test_a_readme_there_is_still_not_data(self, temp_dir):
        (temp_dir / "README.md").write_text("# T\n\nT.")
        (temp_dir / "sub").mkdir()
        (temp_dir / "sub" / "README.md").write_text("# Sub\n\nNothing here.")
        assert not check_compliance(temp_dir).compliant

    def test_one_at_the_depth_limit_is_reported(self, temp_dir):
        make_source(temp_dir)
        deep = temp_dir / "a" / "b" / "c"
        deep.mkdir(parents=True)
        (deep / "README.md").write_text("# C\n\nC.")
        (deep / "x.docx").write_bytes(b"\x00")
        assert [w.paths for w in check_compliance(temp_dir).warnings] == [[deep.resolve()]]


class TestBuildAndQueryAgree:
    """Without curation, the site shows what query finds, minus the views."""

    @staticmethod
    def _shown(source):
        for child in discover_sub_sources(source):
            yield child.path
            yield from TestBuildAndQueryAgree._shown(child)

    def _assert_agree(self, root):
        expected = {
            s.path for s in discover_sources(root)
            if "site" not in s.path.relative_to(root).parts and not is_longecho_site(s.path)
        } - {root}
        shown = list(self._shown(check_compliance(root).source))
        assert len(shown) == len(set(shown))
        assert set(shown) == expected

    def test_a_source_under_a_plain_folder_is_shown(self, temp_dir):
        """The llm-memex layout: data/ has no README, data/arkiv/ does."""
        root = make_source(temp_dir.resolve())
        make_source(root / "data" / "arkiv", "Records")
        result = build_site(root)
        assert result.sources_count == 1
        assert '"location": "data/arkiv"' in (root / "site" / "index.html").read_text()
        self._assert_agree(root)

    @pytest.mark.parametrize("seed", range(25))
    def test_on_random_trees(self, temp_dir, seed):
        rng = random.Random(seed)
        root = make_source(temp_dir.resolve())

        def grow(folder, depth):
            for name in rng.sample(["a", "b", "site", "node_modules", "c"], rng.randint(0, 3)):
                child = folder / name
                child.mkdir()
                if rng.random() < 0.5:
                    stamp = "---\ngenerator: longecho build v0\n---\n" if rng.random() < 0.2 else ""
                    (child / "README.md").write_text(f"{stamp}# {name}\n\nText.")
                if rng.random() < 0.5:
                    (child / rng.choice(["x.json", "x.docx"])).write_bytes(b"\x00")
                if depth < 5:
                    grow(child, depth + 1)

        grow(root, 1)
        # A longecho site holds no sources of its own, so clear any we nested.
        for folder in sorted(root.rglob("*")):
            if folder.is_dir() and is_longecho_site(folder):
                for inner in folder.rglob("README.md"):
                    if inner.parent != folder:
                        inner.unlink()
        self._assert_agree(root)

    def test_is_source_matches_check_compliance(self, temp_dir):
        make_source(temp_dir / "yes")
        (temp_dir / "no").mkdir()
        (temp_dir / "no" / "README.md").write_text("# No\n\nNo data.")
        (temp_dir / "bare").mkdir()
        for name in ("yes", "no", "bare", "missing"):
            path = temp_dir / name
            assert is_source(path) == check_compliance(path).compliant

    def test_links_lead_to_a_source_but_are_not_searched(self, temp_dir):
        root = make_source(temp_dir.resolve())
        make_source(root / "real" / "inner")
        make_source(temp_dir.parent / f"{temp_dir.name}-elsewhere")
        (root / "shortcut").symlink_to("real")          # not a source itself
        (root / "direct").symlink_to("real/inner")      # a second way to one
        (root / "outside").symlink_to(temp_dir.parent / f"{temp_dir.name}-elsewhere")
        try:
            subs = [s.path for s in discover_sub_sources(check_compliance(root).source)]
        finally:
            import shutil

            shutil.rmtree(temp_dir.parent / f"{temp_dir.name}-elsewhere")
        assert subs == [root / "real" / "inner", temp_dir.parent / f"{temp_dir.name}-elsewhere"]


class TestFollowSymlinks:
    def test_loops_end_and_each_source_appears_once(self, temp_dir):
        root = make_source(temp_dir.resolve())
        make_source(root / "a")
        make_source(root / "b")
        (root / "a" / "to_b").symlink_to(root / "b")
        (root / "b" / "to_a").symlink_to(root / "a")
        paths = [s.path for s in discover_sources(root, follow_symlinks=True)]
        assert sorted(paths) == [root, root / "a", root / "b"]

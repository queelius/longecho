"""Tests for the longecho site builder."""

import json
from pathlib import Path

import pytest

from longecho.build import (
    BuildResult,
    _get_data_files,
    _is_foreign_site,
    build_site,
    discover_sub_sources,
    make_json_safe,
    markdown_to_html,
)
from longecho.checker import check_compliance


class TestMarkdownToHtml:
    """Tests for markdown_to_html function."""

    def test_converts_headers(self):
        result = markdown_to_html("# Title")
        assert "<h1>" in result
        assert "Title" in result

    def test_converts_h2(self):
        result = markdown_to_html("## Section")
        assert "<h2>" in result
        assert "Section" in result

    def test_converts_paragraphs(self):
        result = markdown_to_html("This is a paragraph.\n\nAnother one.")
        assert "<p>" in result
        assert "paragraph" in result

    def test_handles_code_blocks(self):
        result = markdown_to_html("```\ncode here\n```")
        assert "<pre><code>" in result
        assert "code here" in result

    def test_sanitizes_script_tags(self):
        result = markdown_to_html("<script>alert('xss')</script>")
        assert "<script>" not in result
        assert "alert" not in result

    def test_sanitizes_event_handlers(self):
        result = markdown_to_html('<img src="x" onerror="alert(1)">')
        assert "onerror" not in result


class TestDiscoverSubSources:
    """Tests for discover_sub_sources function."""

    def test_discovers_sources(self, temp_dir):
        # Create root
        (temp_dir / "README.md").write_text("# Root\n\nRoot archive.")
        (temp_dir / "index.json").write_text("[]")

        # Create a sub-source
        source_dir = temp_dir / "source1"
        source_dir.mkdir()
        (source_dir / "README.md").write_text("# Source 1\n\nA data source.")
        (source_dir / "data.db").touch()

        result = check_compliance(temp_dir)
        assert result.source is not None
        sources = discover_sub_sources(result.source)
        assert len(sources) == 1
        assert sources[0].name == "Source 1"

    def test_ignores_non_compliant_dirs(self, temp_dir):
        (temp_dir / "README.md").write_text("# Root\n\nRoot archive.")
        (temp_dir / "index.json").write_text("[]")

        source_dir = temp_dir / "not_compliant"
        source_dir.mkdir()
        (source_dir / "data.db").touch()  # no README

        result = check_compliance(temp_dir)
        assert result.source is not None
        sources = discover_sub_sources(result.source)
        assert len(sources) == 0

    def test_uses_contents_field(self, temp_dir):
        """When contents is present, only listed paths are included."""
        (temp_dir / "README.md").write_text(
            "---\nname: Root\ncontents:\n  - path: source1/\n---\n# Root\n\nRoot archive."
        )
        (temp_dir / "index.json").write_text("[]")

        # Listed source
        s1 = temp_dir / "source1"
        s1.mkdir()
        (s1 / "README.md").write_text("# Source 1\n\nFirst.")
        (s1 / "data.db").touch()

        # Unlisted source (should be excluded)
        s2 = temp_dir / "source2"
        s2.mkdir()
        (s2 / "README.md").write_text("# Source 2\n\nSecond.")
        (s2 / "data.db").touch()

        result = check_compliance(temp_dir)
        assert result.source is not None
        sources = discover_sub_sources(result.source)
        assert len(sources) == 1
        assert sources[0].name == "Source 1"

    def test_contents_with_only_file_entries_auto_discovers(self, temp_dir):
        """File entries are informational, so they must not hide sub-sources."""
        (temp_dir / "README.md").write_text(
            "---\ncontents:\n  - path: index.json\n---\n# Root\n"
        )
        (temp_dir / "index.json").write_text("[]")
        kid = temp_dir / "kid"
        kid.mkdir()
        (kid / "README.md").write_text("# Kid\n")
        (kid / "a.json").write_text("{}")
        result = check_compliance(temp_dir)
        assert result.source is not None
        assert [s.name for s in discover_sub_sources(result.source)] == ["Kid"]

    def test_empty_contents_auto_discovers(self, temp_dir):
        (temp_dir / "README.md").write_text("---\ncontents: []\n---\n# Root\n")
        (temp_dir / "index.json").write_text("[]")
        kid = temp_dir / "kid"
        kid.mkdir()
        (kid / "README.md").write_text("# Kid\n")
        (kid / "a.json").write_text("{}")
        result = check_compliance(temp_dir)
        assert result.source is not None
        assert [s.name for s in discover_sub_sources(result.source)] == ["Kid"]

    def test_contents_naming_only_an_outside_directory_stays_curated(self, temp_dir):
        """A skipped directory entry must not open the door to auto-discovery."""
        outside = temp_dir / "outside"
        outside.mkdir()
        (outside / "README.md").write_text("# Outside\n")
        (outside / "a.json").write_text("{}")
        root = temp_dir / "root"
        root.mkdir()
        (root / "README.md").write_text("---\ncontents:\n  - path: ext\n---\n# Root\n")
        (root / "a.json").write_text("{}")
        (root / "ext").symlink_to(outside)
        kid = root / "kid"
        kid.mkdir()
        (kid / "README.md").write_text("# Kid\n")
        (kid / "a.json").write_text("{}")
        result = check_compliance(root)
        assert result.source is not None
        assert discover_sub_sources(result.source) == []

    def test_a_symlink_to_itself_is_never_a_sub_source(self, temp_dir):
        (temp_dir / "README.md").write_text("# Root\n")
        (temp_dir / "a.json").write_text("{}")
        (temp_dir / "alias").symlink_to(".")
        result = check_compliance(temp_dir)
        assert result.source is not None
        assert discover_sub_sources(result.source) == []

    def test_a_source_is_never_its_own_sub_source(self, temp_dir):
        (temp_dir / "README.md").write_text(
            "---\ncontents:\n  - path: .\n---\n# Root\n"
        )
        (temp_dir / "a.json").write_text("{}")
        result = check_compliance(temp_dir)
        assert result.source is not None
        assert discover_sub_sources(result.source) == []

    def test_contents_ordering(self, temp_dir):
        """Contents field controls ordering."""
        (temp_dir / "README.md").write_text(
            "---\ncontents:\n  - path: beta/\n  - path: alpha/\n---\n# Root\n\nRoot."
        )
        (temp_dir / "index.json").write_text("[]")

        for name in ["alpha", "beta"]:
            d = temp_dir / name
            d.mkdir()
            (d / "README.md").write_text(f"# {name}\n\nSource {name}.")
            (d / "data.db").touch()

        result = check_compliance(temp_dir)
        assert result.source is not None
        sources = discover_sub_sources(result.source)
        assert len(sources) == 2
        assert sources[0].name == "beta"
        assert sources[1].name == "alpha"

    def test_auto_discovery_alphabetical(self, temp_dir):
        """Without contents, sources are discovered alphabetically."""
        (temp_dir / "README.md").write_text("# Root\n\nRoot.")
        (temp_dir / "index.json").write_text("[]")

        for name in ["charlie", "alpha", "beta"]:
            d = temp_dir / name
            d.mkdir()
            (d / "README.md").write_text(f"# {name}\n\nSource.")
            (d / "data.db").touch()

        result = check_compliance(temp_dir)
        assert result.source is not None
        sources = discover_sub_sources(result.source)
        assert len(sources) == 3
        assert sources[0].name == "alpha"
        assert sources[1].name == "beta"
        assert sources[2].name == "charlie"

    def test_detects_existing_site(self, temp_dir):
        (temp_dir / "README.md").write_text("# Root\n\nRoot.")
        (temp_dir / "index.json").write_text("[]")

        source_dir = temp_dir / "source1"
        source_dir.mkdir()
        (source_dir / "README.md").write_text("# Source 1\n\nA source.")
        (source_dir / "data.db").touch()
        site_dir = source_dir / "site"
        site_dir.mkdir()
        (site_dir / "index.html").write_text("<html></html>")

        result = check_compliance(temp_dir)
        assert result.source is not None
        sources = discover_sub_sources(result.source)
        assert len(sources) == 1
        assert sources[0].has_site is True

    def test_ignores_site_directory(self, temp_dir):
        (temp_dir / "README.md").write_text("# Root\n\nRoot.")
        (temp_dir / "index.json").write_text("[]")

        site_dir = temp_dir / "site"
        site_dir.mkdir()
        (site_dir / "index.html").write_text("<html></html>")

        result = check_compliance(temp_dir)
        assert result.source is not None
        sources = discover_sub_sources(result.source)
        assert len(sources) == 0


class TestBuildSite:
    """Tests for build_site function."""

    def test_requires_compliance(self, temp_dir):
        result = build_site(temp_dir)
        assert result.success is False
        assert "Not a longecho archive" in result.error

    def test_builds_basic_site(self, echo_compliant_dir):
        result = build_site(echo_compliant_dir)

        assert result.success is True
        assert result.output_path is not None
        assert (result.output_path / "index.html").exists()

    def test_generates_site_readme(self, echo_compliant_dir):
        result = build_site(echo_compliant_dir)

        assert result.success is True
        readme = result.output_path / "README.md"
        assert readme.exists()
        content = readme.read_text()
        assert "longecho" in content.lower()

    def test_custom_output_path(self, echo_compliant_dir, temp_dir):
        output = temp_dir / "custom_output"
        result = build_site(echo_compliant_dir, output=output)

        assert result.success is True
        assert result.output_path == output
        assert (output / "index.html").exists()

    def test_nonexistent_path(self):
        result = build_site(Path("/nonexistent/path"))
        assert result.success is False
        assert "does not exist" in result.error

    def test_file_path(self, temp_dir):
        test_file = temp_dir / "test.txt"
        test_file.write_text("test")

        result = build_site(test_file)
        assert result.success is False
        assert "not a directory" in result.error

    def test_sfa_output_is_single_file(self, echo_compliant_dir):
        """Build output should be a single index.html, not multi-file."""
        result = build_site(echo_compliant_dir)
        assert result.success is True

        # Should have index.html and README.md, no subdirectory pages
        html_files = list(result.output_path.glob("**/*.html"))
        assert len(html_files) == 1
        assert html_files[0].name == "index.html"


class TestBuildResult:
    """Tests for BuildResult."""

    def test_success_result(self):
        result = BuildResult(
            success=True,
            output_path=Path("/tmp/site"),
            sources_count=3,
        )
        assert result.success is True
        assert result.sources_count == 3

    def test_failure_result(self):
        result = BuildResult(
            success=False,
            error="Something went wrong",
        )
        assert result.success is False
        assert result.error == "Something went wrong"


@pytest.fixture
def archive_with_sources(temp_dir):
    """Create a longecho archive with sub-sources using frontmatter contents."""
    (temp_dir / "README.md").write_text(
        "---\nname: Test Archive\ndescription: A test archive\n"
        "contents:\n  - path: conversations/\n  - path: bookmarks/\n---\n"
        "# Test Archive\n\nA test archive with multiple sources."
    )
    (temp_dir / "index.json").write_text("[]")

    conv_dir = temp_dir / "conversations"
    conv_dir.mkdir()
    (conv_dir / "README.md").write_text(
        "---\nname: Conversations\ndescription: AI conversation history\n---\n"
        "# Conversations\n\nChat history."
    )
    (conv_dir / "conversations.db").touch()

    btk_dir = temp_dir / "bookmarks"
    btk_dir.mkdir()
    (btk_dir / "README.md").write_text(
        "---\nname: Bookmarks\ndescription: Personal bookmarks\n---\n"
        "# Bookmarks\n\nSaved links."
    )
    (btk_dir / "bookmarks.jsonl").write_text("")

    return temp_dir


class TestBuildWithSources:
    """Tests for building sites with sub-sources."""

    def test_uses_archive_name(self, archive_with_sources):
        result = build_site(archive_with_sources)
        assert result.success is True

        index_content = (result.output_path / "index.html").read_text()
        assert "Test Archive" in index_content

    def test_counts_sources(self, archive_with_sources):
        result = build_site(archive_with_sources)
        assert result.success is True
        assert result.sources_count == 2

    def test_inlines_source_data_as_json(self, archive_with_sources):
        result = build_site(archive_with_sources)
        assert result.success is True

        index_content = (result.output_path / "index.html").read_text()
        assert "Conversations" in index_content
        assert "Bookmarks" in index_content

    def test_sfa_has_query_features(self, archive_with_sources):
        """SFA should include text search functionality."""
        result = build_site(archive_with_sources)
        assert result.success is True

        index_content = (result.output_path / "index.html").read_text()
        assert "matchesQuery" in index_content
        assert "Search sources" in index_content

    def test_sfa_has_search_index(self, archive_with_sources):
        """SFA should build a search index from README content."""
        result = build_site(archive_with_sources)
        assert result.success is True

        index_content = (result.output_path / "index.html").read_text()
        assert "_searchText" in index_content


class TestSiteLink:
    """Tests for linking to source-level interactive sites."""

    def test_source_with_site_has_site_url(self, temp_dir):
        """When a source has site/index.html, the SFA JSON should include site_url."""
        (temp_dir / "README.md").write_text(
            "---\nname: Root\ncontents:\n  - path: data-source/\n---\n# Root\n\nRoot."
        )
        (temp_dir / "data.json").write_text("{}")

        source_dir = temp_dir / "data-source"
        source_dir.mkdir()
        (source_dir / "README.md").write_text("# Data Source\n\nHas its own viewer.")
        (source_dir / "data.db").touch()
        site_dir = source_dir / "site"
        site_dir.mkdir()
        (site_dir / "README.md").write_text("---\ngenerator: ctk\n---\nViewer.")
        (site_dir / "index.html").write_text("<html><body>Viewer</body></html>")

        result = build_site(temp_dir)
        assert result.success is True

        index_content = (result.output_path / "index.html").read_text()
        assert "site_url" in index_content
        assert "Open interactive viewer" in index_content

    def test_source_without_site_has_null_site_url(self, temp_dir):
        """When a source has no site/, site_url should be null."""
        import re
        (temp_dir / "README.md").write_text(
            "---\nname: Root\ncontents:\n  - path: plain/\n---\n# Root\n\nRoot."
        )
        (temp_dir / "data.json").write_text("{}")

        plain_dir = temp_dir / "plain"
        plain_dir.mkdir()
        (plain_dir / "README.md").write_text("# Plain\n\nNo viewer.")
        (plain_dir / "data.db").touch()

        result = build_site(temp_dir)
        assert result.success is True

        index_content = (result.output_path / "index.html").read_text()
        match = re.search(r'var ROOT = (.+?);\n', index_content)
        assert match is not None
        root_data = json.loads(match.group(1))
        # Root's child "plain" has no site
        assert root_data["children"][0]["site_url"] is None


@pytest.fixture
def nested_archive(temp_dir):
    """Create a 3-level nested archive: root > conversations > chatgpt."""
    (temp_dir / "README.md").write_text(
        "---\nname: Root\ndescription: Root archive\n"
        "contents:\n  - path: conversations/\n---\n"
        "# Root\n\nRoot archive."
    )
    (temp_dir / "data.json").write_text("{}")

    conv_dir = temp_dir / "conversations"
    conv_dir.mkdir()
    (conv_dir / "README.md").write_text(
        "---\nname: Conversations\ndescription: Chat history\n"
        "contents:\n  - path: chatgpt/\n---\n"
        "# Conversations\n\nAll chats."
    )
    (conv_dir / "conversations.db").touch()

    chatgpt_dir = conv_dir / "chatgpt"
    chatgpt_dir.mkdir()
    (chatgpt_dir / "README.md").write_text(
        "---\nname: ChatGPT\ndescription: ChatGPT exports\n---\n"
        "# ChatGPT\n\nExported from OpenAI."
    )
    (chatgpt_dir / "conversations.jsonl").write_text("")

    return temp_dir


class TestRecursiveBuild:
    """Tests for recursive nested source building."""

    def test_builds_nested_children(self, nested_archive):
        result = build_site(nested_archive)
        assert result.success is True

        index_content = (result.output_path / "index.html").read_text()
        # All three levels should appear in the SFA
        assert "Conversations" in index_content
        assert "ChatGPT" in index_content

    def test_counts_all_nested_sources(self, nested_archive):
        result = build_site(nested_archive)
        assert result.success is True
        # 1 (conversations) + 1 (chatgpt) = 2 total
        assert result.sources_count == 2

    def test_children_in_json_structure(self, nested_archive):
        """Verify the JSON data has nested children arrays."""
        import re
        result = build_site(nested_archive)
        assert result.success is True

        index_content = (result.output_path / "index.html").read_text()
        match = re.search(r'var ROOT = (.+?);\n', index_content)
        assert match is not None
        root_data = json.loads(match.group(1))

        # Root is a single source object with its own children
        assert root_data["name"] == "Root"
        assert len(root_data["children"]) == 1
        assert root_data["children"][0]["name"] == "Conversations"
        # Conversations has 1 child (chatgpt)
        assert len(root_data["children"][0]["children"]) == 1
        assert root_data["children"][0]["children"][0]["name"] == "ChatGPT"
        # ChatGPT has no children
        assert len(root_data["children"][0]["children"][0]["children"]) == 0


class TestMakeJsonSafe:
    """Tests for make_json_safe function."""

    def test_converts_date(self):
        from datetime import date
        result = make_json_safe({"date": date(2026, 2, 18)})
        assert result == {"date": "2026-02-18"}
        # Verify it's actually JSON-serializable
        json.dumps(result)

    def test_converts_datetime(self):
        from datetime import datetime
        dt = datetime(2026, 2, 18, 14, 30, 0)
        result = make_json_safe({"created": dt})
        assert result == {"created": "2026-02-18T14:30:00"}
        json.dumps(result)

    def test_handles_nested(self):
        from datetime import date
        data = {"meta": {"date": date(2026, 1, 1)}, "items": [date(2025, 6, 15)]}
        result = make_json_safe(data)
        assert result == {"meta": {"date": "2026-01-01"}, "items": ["2025-06-15"]}
        json.dumps(result)

    def test_passes_through_normal_types(self):
        data = {"name": "test", "count": 42, "flag": True, "items": [1, "two"]}
        assert make_json_safe(data) == data

    def test_sets_become_sorted_lists(self):
        result = make_json_safe({"tags": {"b", "a"}, "pair": ("x", 1)})
        assert result == {"tags": ["a", "b"], "pair": ["x", 1]}
        json.dumps(result)

    def test_date_keys_become_strings(self):
        from datetime import date
        result = make_json_safe({date(2024, 1, 1): "new year", 3: "three", True: 1})
        assert result == {"2024-01-01": "new year", "3": "three", "true": 1}
        json.dumps(result, sort_keys=True)  # the site's tojson sorts keys

    def test_build_survives_mixed_key_types(self, temp_dir):
        (temp_dir / "README.md").write_text("---\nm:\n  2024-01-01: x\n  3: y\n  b: z\n---\n# T\n")
        (temp_dir / "a.json").write_text("{}")
        assert build_site(temp_dir).success

    def test_any_other_yaml_value_still_serializes(self):
        json.dumps(make_json_safe({"blob": b"\x00\x01"}))

    def test_build_survives_a_yaml_set_in_frontmatter(self, temp_dir):
        (temp_dir / "README.md").write_text("---\nextra: !!set {a: null}\n---\n# T\n")
        (temp_dir / "a.json").write_text("{}")
        assert build_site(temp_dir).success


class TestRecursiveDataFiles:
    """Tests for _get_data_files walking nested directories."""

    def _make_source(self, temp_dir):
        (temp_dir / "README.md").write_text("# Test\n\nTest source.")
        result = check_compliance(temp_dir)
        assert result.source is not None
        return result.source

    def test_finds_top_level_files(self, temp_dir):
        (temp_dir / "data.json").write_text("{}")
        source = self._make_source(temp_dir)

        files = _get_data_files(source, temp_dir / "site")
        names = [f["name"] for f in files]
        assert "data.json" in names

    def test_finds_nested_files(self, temp_dir):
        """Files in subdirectories should be found (within max scan depth)."""
        (temp_dir / "data.json").write_text("{}")
        data_dir = temp_dir / "data"
        data_dir.mkdir()
        (data_dir / "records.jsonl").write_text("")
        source = self._make_source(temp_dir)

        files = _get_data_files(source, temp_dir / "site")
        names = [f["name"] for f in files]
        assert "data.json" in names
        # Nested file uses relative path as display name
        assert "data/records.jsonl" in names

    def test_stops_at_nested_sources(self, temp_dir):
        """Don't descend into directories that are themselves compliant sources."""
        (temp_dir / "top.json").write_text("{}")

        # A nested source: it has its own README
        sub = temp_dir / "subsource"
        sub.mkdir()
        (sub / "README.md").write_text("# Sub\n\nA sub-source.")
        (sub / "sub.jsonl").write_text("")

        source = self._make_source(temp_dir)
        files = _get_data_files(source, temp_dir / "site")
        names = [f["name"] for f in files]
        assert "top.json" in names
        # sub.jsonl belongs to the sub-source, not the parent
        assert not any("sub.jsonl" in n for n in names)

    def test_skips_site_directory(self, temp_dir):
        """site/ subdirectory should never appear in data files (it's a viewer)."""
        (temp_dir / "data.json").write_text("{}")
        site_dir = temp_dir / "site"
        site_dir.mkdir()
        (site_dir / "README.md").write_text("---\ngenerator: ctk\n---\n")
        (site_dir / "index.html").write_text("<html>viewer</html>")

        source = self._make_source(temp_dir)
        files = _get_data_files(source, temp_dir / "site_output")
        names = [f["name"] for f in files]
        assert "data.json" in names
        assert not any("index.html" in n for n in names)

    def test_excludes_readme_and_excluded_files(self, temp_dir):
        """README.md, CLAUDE.md, etc. should not be listed as data files."""
        (temp_dir / "CLAUDE.md").write_text("# Claude notes")
        (temp_dir / "data.json").write_text("{}")
        source = self._make_source(temp_dir)

        files = _get_data_files(source, temp_dir / "site")
        names = [f["name"] for f in files]
        assert "data.json" in names
        assert "README.md" not in names
        assert "CLAUDE.md" not in names


class TestLinksResolveFromThePage:
    """Every link in the SFA must reach its file when followed from index.html."""

    def _root_data(self, output_path):
        import re
        html = (output_path / "index.html").read_text()
        match = re.search(r"var ROOT = (.+?);\n", html)
        assert match is not None
        return json.loads(match.group(1))

    def _archive(self, temp_dir):
        (temp_dir / "README.md").write_text("# Root\n\nRoot.")
        (temp_dir / "top.json").write_text("{}")
        child = temp_dir / "photos"
        child.mkdir()
        (child / "README.md").write_text("# Photos\n\nPhotos.")
        (child / "a.png").write_bytes(b"png")
        (child / "site").mkdir()
        (child / "site" / "README.md").write_text("---\ngenerator: photo-memex\n---\n")
        (child / "site" / "index.html").write_text("<html>viewer</html>")
        return temp_dir

    def _assert_links_resolve(self, output_path, data):
        for f in data["data_files"]:
            target = (output_path / f["path"]).resolve()
            assert target.is_file(), f["path"]
        if data["site_url"]:
            assert (output_path / data["site_url"]).resolve().is_file(), data["site_url"]
        for child in data["children"]:
            self._assert_links_resolve(output_path, child)

    def test_default_site_dir(self, temp_dir):
        result = build_site(self._archive(temp_dir))
        assert result.success and result.output_path is not None
        data = self._root_data(result.output_path)
        assert data["children"][0]["site_url"] == "../photos/site/index.html"
        self._assert_links_resolve(result.output_path, data)

    def test_custom_output_inside_the_archive(self, temp_dir):
        archive = self._archive(temp_dir)
        result = build_site(archive, output=archive / "views" / "all")
        assert result.success and result.output_path is not None
        self._assert_links_resolve(result.output_path, self._root_data(result.output_path))

    def test_hrefs_are_url_encoded(self, temp_dir):
        from urllib.parse import unquote

        (temp_dir / "README.md").write_text("# Root\n\nRoot.")
        for name in ("a #1.png", "q?.json", "100%25.txt", "javascript:x.txt"):
            (temp_dir / name).write_text("x")
        result = build_site(temp_dir)
        assert result.success and result.output_path is not None
        data = self._root_data(result.output_path)
        by_name = {f["name"]: f["path"] for f in data["data_files"]}
        assert by_name["a #1.png"] == "../a%20%231.png"
        assert by_name["javascript:x.txt"] == "../javascript%3Ax.txt"
        for name, href in by_name.items():
            assert (result.output_path / unquote(href)).resolve() == (temp_dir / name).resolve()

    def test_symlinked_child_outside_the_archive_uses_file_uri(self, temp_dir):
        import os

        archive = temp_dir / "archive"
        archive.mkdir()
        (archive / "README.md").write_text("# Root\n\nRoot.")
        (archive / "top.json").write_text("{}")
        ext = temp_dir / "ext"
        ext.mkdir()
        (ext / "README.md").write_text("# Ext\n\nElsewhere.")
        (ext / "a.png").write_bytes(b"png")
        os.symlink(ext, archive / "photos")
        result = build_site(archive)
        assert result.success and result.output_path is not None
        child = self._root_data(result.output_path)["children"][0]
        assert child["data_files"][0]["path"].startswith("file://")

    def test_output_outside_the_archive_uses_file_uris(self, temp_dir):
        archive = temp_dir / "archive"
        archive.mkdir()
        self._archive(archive)
        result = build_site(archive, output=temp_dir / "elsewhere")
        assert result.success and result.output_path is not None
        data = self._root_data(result.output_path)
        assert data["data_files"][0]["path"].startswith("file://")
        assert data["children"][0]["site_url"].startswith("file://")


class TestOutputSafety:
    """build must never overwrite the archive's own README."""

    def _archive(self, temp_dir):
        (temp_dir / "README.md").write_text("# Mine\n\nMy words.")
        (temp_dir / "a.json").write_text("{}")
        return temp_dir

    def test_refuses_output_equal_to_archive(self, temp_dir):
        archive = self._archive(temp_dir)
        result = build_site(archive, output=archive, force=True)
        assert not result.success
        assert (archive / "README.md").read_text() == "# Mine\n\nMy words."

    def test_refuses_output_that_contains_the_archive(self, temp_dir):
        archive = temp_dir / "inner"
        archive.mkdir()
        self._archive(archive)
        (temp_dir / "README.md").write_text("# Parent\n\nParent.")
        result = build_site(archive, output=temp_dir, force=True)
        assert not result.success
        assert (temp_dir / "README.md").read_text() == "# Parent\n\nParent."

    def test_rebuilding_into_a_custom_output_does_not_nest_it(self, temp_dir):
        archive = self._archive(temp_dir)
        out = archive / "viewer"
        assert build_site(archive, output=out).success
        second = build_site(archive, output=out)
        assert second.success and second.sources_count == 0

    def test_refuses_a_site_dir_symlinked_to_the_archive(self, temp_dir):
        archive = self._archive(temp_dir)
        (archive / "site").symlink_to(archive)
        result = build_site(archive, force=True)
        assert not result.success
        assert (archive / "README.md").read_text() == "# Mine\n\nMy words."


class TestBuildCycles:
    """A tree that points back at itself builds once and stops."""

    def test_contents_listing_the_source_itself(self, temp_dir):
        (temp_dir / "README.md").write_text(
            "---\ncontents:\n  - path: .\n---\n# Root\n"
        )
        (temp_dir / "a.json").write_text("{}")
        result = build_site(temp_dir)
        assert result.success and result.sources_count == 0

    def test_symlink_back_to_an_ancestor(self, temp_dir):
        (temp_dir / "README.md").write_text("# Root\n")
        (temp_dir / "a.json").write_text("{}")
        kid = temp_dir / "kid"
        kid.mkdir()
        (kid / "README.md").write_text("# Kid\n")
        (kid / "b.json").write_text("{}")
        (kid / "up").symlink_to(temp_dir)
        result = build_site(temp_dir)
        assert result.success and result.sources_count == 1

    def test_contents_listing_a_symlink_loop(self, temp_dir):
        (temp_dir / "README.md").write_text("---\ncontents:\n  - path: loop\n---\n# Root\n")
        (temp_dir / "a.json").write_text("{}")
        (temp_dir / "loop").symlink_to("loop")
        assert build_site(temp_dir).success

    def test_a_fifo_named_readme_is_never_opened(self, temp_dir):
        import os
        import threading

        (temp_dir / "README.md").write_text("# Root\n")
        (temp_dir / "a.json").write_text("{}")
        (temp_dir / "kid").mkdir()
        os.mkfifo(temp_dir / "kid" / "README.md")
        outcome = []
        worker = threading.Thread(target=lambda: outcome.append(build_site(temp_dir)), daemon=True)
        worker.start()
        worker.join(10)
        assert outcome and outcome[0].success, "build blocked reading a FIFO"

    def test_symlink_into_unreadable_directory(self, temp_dir):
        import os

        if os.geteuid() == 0:
            pytest.skip("root can read everything")
        (temp_dir / "README.md").write_text("# Root\n")
        (temp_dir / "a.json").write_text("{}")
        locked = temp_dir / "locked"
        (locked / "sub").mkdir(parents=True)
        os.symlink(locked / "sub", temp_dir / "link")
        locked.chmod(0)
        try:
            assert build_site(temp_dir).success
        finally:
            locked.chmod(0o755)


class TestSanitizer:
    """README HTML keeps formatting but loses anything that can run."""

    def test_entity_encoded_javascript_href(self):
        html = markdown_to_html('<a href="jav&#97;script:alert(1)">x</a>')
        assert "javascript" not in html.lower() and "jav&#97;" not in html

    def test_unquoted_and_data_uris(self):
        html = markdown_to_html("<a href=javascript:alert(1)>x</a> <img src=data:text/html,x>")
        assert "javascript" not in html and "data:" not in html

    def test_keeps_safe_markup(self):
        md = "# T\n\n**b** [link](https://example.com) [rel](photos/a.png)\n\n| a |\n|---|\n| 1 |\n\n![alt](p.png)"
        html = markdown_to_html(md)
        for piece in ("<h1>", "<strong>", 'href="https://example.com"',
                      'href="photos/a.png"', "<table>", '<img alt="alt" src="p.png"'):
            assert piece in html, piece

    def test_drops_style_iframe_and_handlers(self):
        html = markdown_to_html('<style>p{}</style><iframe src="x"></iframe><p onclick="x">t</p>')
        assert "style" not in html and "iframe" not in html and "onclick" not in html
        assert "<p>t</p>" in html

    def test_malformed_url_is_dropped_not_fatal(self):
        html = markdown_to_html('<a href="http://[">bad</a> after')
        assert "href" not in html and "bad" in html and "after" in html

    def test_void_embed_does_not_swallow_what_follows(self):
        html = markdown_to_html('<embed src="x">\n\n<p>Preserve me</p>')
        assert "embed" not in html and "<p>Preserve me</p>" in html


class TestDataFileEntries:
    """Each data file entry says whether it is durable and how it previews."""

    def _files(self, temp_dir):
        (temp_dir / "README.md").write_text("# Test\n\nTest source.")
        source = check_compliance(temp_dir).source
        assert source is not None
        return {f["name"]: f for f in _get_data_files(source, temp_dir / "site")}

    def test_unrecognized_files_are_listed_and_flagged(self, temp_dir):
        (temp_dir / "a.json").write_text("{}")
        (temp_dir / "b.heic").write_bytes(b"\x00\xffheic")
        (temp_dir / "c.py").write_text("print(1)\n")
        files = self._files(temp_dir)
        assert files["a.json"]["durable"] is True
        assert files["a.json"]["warns"] is False
        assert files["b.heic"]["durable"] is False
        assert files["b.heic"]["warns"] is True
        # Not in the format list, but a text editor opens it: listed, not flagged
        assert files["c.py"]["durable"] is False
        assert files["c.py"]["warns"] is False

    def test_preview_kind_comes_from_the_registry(self, temp_dir):
        for name in ("p.png", "s.mp3", "v.mp4", "d.pdf", "t.tiff"):
            (temp_dir / name).write_bytes(b"x")
        files = self._files(temp_dir)
        assert files["p.png"]["preview"] == "image"
        assert files["s.mp3"]["preview"] == "audio"
        assert files["v.mp4"]["preview"] == "video"
        assert files["d.pdf"]["preview"] is None
        assert files["t.tiff"]["preview"] is None

    def test_sqlite_sidecars_are_not_listed(self, temp_dir):
        (temp_dir / "mail.db").write_bytes(b"x")
        (temp_dir / "mail.db-wal").write_bytes(b"x")
        (temp_dir / "mail.db-shm").write_bytes(b"x")
        assert list(self._files(temp_dir)) == ["mail.db"]


class TestIsForeignSite:
    """Tests for _is_foreign_site detection."""

    def test_empty_dir_is_not_foreign(self, temp_dir):
        is_foreign, gen = _is_foreign_site(temp_dir)
        assert is_foreign is False
        assert gen == ""

    def test_index_without_readme_is_foreign(self, temp_dir):
        """A viewer with no README (e.g. a memex HTML export) is protected."""
        (temp_dir / "index.html").write_text("<html>viewer</html>")
        is_foreign, gen = _is_foreign_site(temp_dir)
        assert is_foreign is True
        assert "unknown" in gen

    def test_readme_without_frontmatter_is_foreign(self, temp_dir):
        (temp_dir / "README.md").write_text("# Some site\n\nNo frontmatter.")
        is_foreign, gen = _is_foreign_site(temp_dir)
        assert is_foreign is True
        assert "unknown" in gen

    def test_readme_without_generator_is_foreign(self, temp_dir):
        (temp_dir / "README.md").write_text(
            "---\nname: Some Site\n---\n# Some site\n\nNo generator field."
        )
        is_foreign, gen = _is_foreign_site(temp_dir)
        assert is_foreign is True
        assert "unknown" in gen

    def test_longecho_generator(self, temp_dir):
        (temp_dir / "README.md").write_text(
            "---\ngenerator: longecho build v0.3.0\n---\n# Our site"
        )
        is_foreign, gen = _is_foreign_site(temp_dir)
        assert is_foreign is False
        assert "longecho build" in gen

    def test_foreign_generator(self, temp_dir):
        (temp_dir / "README.md").write_text(
            "---\ngenerator: ctk v2.1\n---\n# CTK-generated site"
        )
        is_foreign, gen = _is_foreign_site(temp_dir)
        assert is_foreign is True
        assert gen == "ctk v2.1"


class TestRootSourceRendering:
    """Tests for the unified home/detail view (root as a full source)."""

    def test_root_readme_inlined(self, temp_dir):
        """Root source's README content should appear in the SFA."""
        (temp_dir / "README.md").write_text(
            "---\nname: Root Archive\n---\n"
            "# Root Archive\n\nThis description has a UNIQUE_ROOT_TOKEN."
        )
        (temp_dir / "data.json").write_text("{}")

        result = build_site(temp_dir)
        assert result.success is True
        index_content = (result.output_path / "index.html").read_text()
        assert "UNIQUE_ROOT_TOKEN" in index_content

    def test_root_data_files_rendered(self, temp_dir):
        """Root source's direct data files should appear in the SFA JSON."""
        import re
        (temp_dir / "README.md").write_text("# Root\n\nRoot archive.")
        (temp_dir / "root_data.jsonl").write_text("")
        (temp_dir / "root_config.json").write_text("{}")

        result = build_site(temp_dir)
        assert result.success is True

        index_content = (result.output_path / "index.html").read_text()
        match = re.search(r'var ROOT = (.+?);\n', index_content)
        assert match is not None
        root_data = json.loads(match.group(1))

        file_names = [f["name"] for f in root_data["data_files"]]
        assert "root_data.jsonl" in file_names
        assert "root_config.json" in file_names

    def test_root_site_url_is_self_skipped(self, temp_dir):
        """Root's site_url should be None (don't link to self)."""
        import re
        (temp_dir / "README.md").write_text("# Root\n\nRoot archive.")
        (temp_dir / "data.json").write_text("{}")

        # First build creates a site/
        result1 = build_site(temp_dir)
        assert result1.success is True

        # Second build should see the existing site but skip self-reference
        result2 = build_site(temp_dir)
        assert result2.success is True

        index_content = (result2.output_path / "index.html").read_text()
        match = re.search(r'var ROOT = (.+?);\n', index_content)
        assert match is not None
        root_data = json.loads(match.group(1))
        assert root_data["site_url"] is None

    def test_root_with_no_children_still_renders(self, temp_dir):
        """An archive with only direct files (no sub-sources) should render."""
        (temp_dir / "README.md").write_text(
            "# Single-Level Archive\n\nNo sub-sources, just data."
        )
        (temp_dir / "data.json").write_text('{"hello": "world"}')

        result = build_site(temp_dir)
        assert result.success is True
        assert result.sources_count == 0  # no children
        index_content = (result.output_path / "index.html").read_text()
        assert "Single-Level Archive" in index_content


class TestForeignSiteProtection:
    """Tests for build_site refusing to overwrite foreign-generated sites."""

    def test_refuses_to_overwrite_foreign_site(self, echo_compliant_dir):
        """Build should fail cleanly when output contains a foreign site."""
        site_dir = echo_compliant_dir / "site"
        site_dir.mkdir()
        (site_dir / "README.md").write_text(
            "---\nname: CTK Viewer\ngenerator: ctk v2.1\n---\n# CTK"
        )
        (site_dir / "index.html").write_text("<html>CTK VIEWER</html>")

        result = build_site(echo_compliant_dir)
        assert result.success is False
        assert "ctk" in result.error.lower()

        # Existing files must not be touched
        assert "CTK VIEWER" in (site_dir / "index.html").read_text()

    def test_force_overwrites_foreign_site(self, echo_compliant_dir):
        """--force bypasses the foreign-site check."""
        site_dir = echo_compliant_dir / "site"
        site_dir.mkdir()
        (site_dir / "README.md").write_text(
            "---\ngenerator: ctk v2.1\n---\n# CTK"
        )
        (site_dir / "index.html").write_text("<html>CTK VIEWER</html>")

        result = build_site(echo_compliant_dir, force=True)
        assert result.success is True
        # Original content overwritten
        assert "CTK VIEWER" not in (site_dir / "index.html").read_text()

    def test_refuses_unstamped_viewer(self, echo_compliant_dir):
        """A site/ with no README is someone else's viewer: leave it alone."""
        site_dir = echo_compliant_dir / "site"
        site_dir.mkdir()
        (site_dir / "index.html").write_text("<html>MEMEX VIEWER</html>")

        result = build_site(echo_compliant_dir)
        assert result.success is False
        assert "--force" in result.error
        assert "MEMEX VIEWER" in (site_dir / "index.html").read_text()

    def test_force_overwrites_unstamped_viewer(self, echo_compliant_dir):
        site_dir = echo_compliant_dir / "site"
        site_dir.mkdir()
        (site_dir / "index.html").write_text("<html>MEMEX VIEWER</html>")

        result = build_site(echo_compliant_dir, force=True)
        assert result.success is True
        assert "MEMEX VIEWER" not in (site_dir / "index.html").read_text()

    def test_output_path_is_a_file_is_refused(self, echo_compliant_dir, temp_dir):
        target = temp_dir / "notes.txt"
        target.write_text("keep me")
        result = build_site(echo_compliant_dir, output=target)
        assert result.success is False
        assert target.read_text() == "keep me"

    def test_existing_empty_site_dir_ok(self, echo_compliant_dir):
        (echo_compliant_dir / "site").mkdir()
        result = build_site(echo_compliant_dir)
        assert result.success is True

    def test_overwrites_own_previous_site(self, echo_compliant_dir):
        """Sites generated by longecho build should be freely overwritable."""
        result1 = build_site(echo_compliant_dir)
        assert result1.success is True

        # Second build should succeed without --force
        result2 = build_site(echo_compliant_dir)
        assert result2.success is True

    def test_empty_output_directory_ok(self, echo_compliant_dir, temp_dir):
        """Building to an empty or non-existent directory should work."""
        empty_out = temp_dir / "fresh_output"
        result = build_site(echo_compliant_dir, output=empty_out)
        assert result.success is True
        assert (empty_out / "index.html").exists()


def site_data(output_path):
    """The JSON the page was given."""
    html = (output_path / "index.html").read_text()
    start = html.index("var ROOT = ") + len("var ROOT = ")
    return json.JSONDecoder().raw_decode(html[start:])[0]


class TestGuide:
    """File entries in contents are the producer's guide, shown first."""

    def _build(self, temp_dir, contents):
        (temp_dir / "README.md").write_text(
            "---\n" + json.dumps({"contents": contents}) + "\n---\n# T\n\nT."
        )
        result = build_site(temp_dir)
        assert result.success
        return site_data(result.output_path)

    def test_links_and_descriptions_in_order(self, temp_dir):
        (temp_dir / "text").mkdir()
        (temp_dir / "text" / "index.md").write_text("# I")
        (temp_dir / "a b.json").write_text("{}")
        data = self._build(temp_dir, [
            {"path": "text/index.md", "description": "Start here"},
            {"path": "a b.json"},
        ])
        assert data["guide"] == [
            {"name": "text/index.md", "path": "../text/index.md", "description": "Start here"},
            {"name": "a b.json", "path": "../a%20b.json", "description": ""},
        ]

    def test_leaves_out_what_is_shown_elsewhere_or_not_there(self, temp_dir):
        outside = temp_dir.parent / f"{temp_dir.name}-outside.txt"
        outside.write_text("x")
        try:
            child = temp_dir / "child"
            child.mkdir()
            (child / "README.md").write_text("# C\n\nC.")
            (child / "a.json").write_text("{}")
            (temp_dir / "plain").mkdir()
            data = self._build(temp_dir, [
                {"path": "child"}, {"path": "missing.txt"}, {"path": "."},
                {"path": f"../{outside.name}"}, {"path": 3}, {"path": "nul\0"},
                {"path": "site/index.html"}, {"path": "plain", "description": 7},
            ])
        finally:
            outside.unlink()
        assert [(g["name"], g["description"]) for g in data["guide"]] == [("plain", "7")]
        assert [c["name"] for c in data["children"]] == ["C"]


class TestReadmeInThePage:
    def _html(self, temp_dir, readme, **build):
        (temp_dir / "README.md").write_text(readme)
        (temp_dir / "a.json").write_text("{}")
        return site_data(build_site(temp_dir, **build).output_path)["readme_html"]

    def test_frontmatter_is_not_printed_as_text(self, temp_dir):
        html = self._html(temp_dir, "---\nname: X\nsecret_key: v\n---\n# T\n\nBody.")
        assert "secret_key" not in html and "<p>Body.</p>" in html

    def test_relative_links_work_from_the_page(self, temp_dir):
        (temp_dir / "two words.md").write_text("x")
        html = self._html(
            temp_dir, "# T\n\n[a](a.json) [b](<two words.md#part>) ![i](two%20words.md?v=1)"
        )
        assert 'href="../a.json"' in html
        assert 'href="../two%20words.md#part"' in html
        assert 'src="../two%20words.md?v=1"' in html

    def test_other_links_are_left_alone(self, temp_dir):
        html = self._html(
            temp_dir, "# T\n\n[w](https://example.com/a.json) [f](#part) [m](missing.md)"
        )
        for url in ("https://example.com/a.json", "#part", "missing.md"):
            assert f'href="{url}"' in html

    def test_links_out_of_the_archive_are_left_as_written(self, temp_dir):
        """Rewriting them would put this computer's paths into the page."""
        outside = temp_dir.parent / f"{temp_dir.name}-outside.md"
        outside.write_text("x")
        try:
            html = self._html(temp_dir, f"# T\n\n[o](../{outside.name}) [h](/etc/hostname)")
        finally:
            outside.unlink()
        assert f'href="../{outside.name}"' in html and 'href="/etc/hostname"' in html
        assert "file://" not in html

    def test_a_childs_links_start_from_the_child(self, temp_dir):
        child = temp_dir / "child"
        child.mkdir()
        (child / "README.md").write_text("# C\n\n[x](x.json)")
        (child / "x.json").write_text("{}")
        (temp_dir / "README.md").write_text("# T\n\nT.")
        data = site_data(build_site(temp_dir).output_path)
        assert 'href="../child/x.json"' in data["children"][0]["readme_html"]


class TestUnusualNames:
    def test_a_number_as_a_name(self, temp_dir):
        """YAML reads `name: 2024` as a number."""
        year = temp_dir / "y"
        year.mkdir()
        (year / "README.md").write_text("---\nname: 2024\ndescription: 7\n---\n")
        (year / "a.json").write_text("{}")
        (temp_dir / "README.md").write_text("# T\n\nT.")
        result = build_site(temp_dir)
        assert result.success
        child = site_data(result.output_path)["children"][0]
        assert (child["name"], child["description"]) == ("2024", "7")
        assert "2024" in (result.output_path / "README.md").read_text()

    def test_a_file_name_that_is_not_utf8(self, temp_dir):
        import os

        (temp_dir / "README.md").write_text("# T\n\nT.")
        try:
            with open(os.fsencode(temp_dir) + b"/caf\xe9.json", "w") as f:
                f.write("{}")
        except OSError:
            pytest.skip("this filesystem only takes UTF-8 names")
        data = site_data(build_site(temp_dir).output_path)
        assert data["data_files"][0]["path"] == "../caf%E9.json"


class TestSiteFiles:
    def test_a_link_in_the_site_is_replaced_not_written_through(self, temp_dir):
        (temp_dir / "README.md").write_text("# T\n\nT.")
        (temp_dir / "keep.md").write_text("precious")
        site = temp_dir / "site"
        site.mkdir()
        (site / "README.md").write_text("---\ngenerator: longecho build v0\n---\n")
        (site / "index.html").symlink_to(temp_dir / "keep.md")
        assert build_site(temp_dir).success
        assert (temp_dir / "keep.md").read_text() == "precious"
        assert not (site / "index.html").is_symlink()
        assert not list(site.glob(".*.tmp"))

    def test_a_folder_name_that_is_not_utf8(self, temp_dir):
        import os

        (temp_dir / "README.md").write_text("# T\n\nT.")
        folder = os.fsencode(temp_dir) + b"/caf\xe9"
        try:
            os.mkdir(folder)
        except OSError:
            pytest.skip("this filesystem only takes UTF-8 names")
        with open(folder + b"/README.md", "w") as f:
            f.write("no heading here\n")
        with open(folder + b"/a.json", "w") as f:
            f.write("{}")
        result = build_site(temp_dir)
        assert result.success
        assert "caf\\udce9" in (result.output_path / "README.md").read_text()


class TestChildLocation:
    def test_same_named_children_can_be_told_apart(self, temp_dir):
        (temp_dir / "README.md").write_text("# T\n\nT.")
        for folder in ("one", "two"):
            (temp_dir / folder).mkdir()
            (temp_dir / folder / "README.md").write_text("# Archive\n\nA.")
            (temp_dir / folder / "a.json").write_text("{}")
        data = site_data(build_site(temp_dir).output_path)
        assert [c["location"] for c in data["children"]] == ["one", "two"]

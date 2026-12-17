"""Tests for README parsing with frontmatter extraction."""

import datetime

from longecho.readme import parse_readme, pick_readme, split_frontmatter


class TestSplitFrontmatter:
    """Tests for _split_frontmatter function."""

    def test_no_frontmatter(self):
        fm, body = split_frontmatter("# Title\n\nContent here.")
        assert fm is None
        assert body == "# Title\n\nContent here."

    def test_yaml_frontmatter(self):
        content = "---\ntitle: Hello\ndate: 2024-01-15\n---\n# Title\n\nContent."
        fm, body = split_frontmatter(content)
        assert fm == {"title": "Hello", "date": datetime.date(2024, 1, 15)}
        assert body.strip() == "# Title\n\nContent."

    def test_empty_frontmatter(self):
        content = "---\n---\n# Title"
        fm, body = split_frontmatter(content)
        assert fm is None  # empty YAML returns None
        assert "# Title" in body

    def test_no_closing_delimiter(self):
        content = "---\ntitle: Hello\n# No closing delimiter"
        fm, body = split_frontmatter(content)
        assert fm is None  # malformed = no frontmatter
        assert content == body  # return original content as body

    def test_frontmatter_must_start_at_beginning(self):
        content = "Some text\n---\ntitle: Hello\n---\nMore text"
        fm, body = split_frontmatter(content)
        assert fm is None
        assert body == content


class TestParseReadme:
    """Tests for parse_readme function."""

    def test_simple_readme(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("# My Project\n\nA great project.\n\nMore details.")
        result = parse_readme(readme)
        assert result is not None
        assert result.title == "My Project"
        assert result.summary == "A great project."

    def test_readme_with_frontmatter(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text(
            "---\ntitle: Custom Title\ndescription: Custom desc\n---\n"
            "# Heading\n\nFirst paragraph."
        )
        result = parse_readme(readme)
        assert result.frontmatter == {"title": "Custom Title", "description": "Custom desc"}
        assert result.title == "Heading"
        assert result.summary == "First paragraph."

    def test_no_heading(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("Just a paragraph with no heading.")
        result = parse_readme(readme)
        assert result.title is None
        assert result.summary == "Just a paragraph with no heading."

    def test_multiline_paragraph(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("# Title\n\nFirst line\nsecond line.\n\nSecond paragraph.")
        result = parse_readme(readme)
        assert result.summary == "First line second line."

    def test_nonexistent_file(self, tmp_path):
        result = parse_readme(tmp_path / "NOPE.md")
        assert result is None

    def test_skips_subheadings_before_paragraph(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("# Title\n\n## Section\n\nActual content.")
        result = parse_readme(readme)
        assert result.title == "Title"
        assert result.summary == "Actual content."

    def test_summary_truncation(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("# Title\n\n" + "x" * 600)
        result = parse_readme(readme)
        assert len(result.summary) <= 500

    def test_skips_html_comment(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("<!-- license header -->\n\n# T\n\nReal description.")
        result = parse_readme(readme)
        assert result.title == "T"
        assert result.summary == "Real description."

    def test_skips_badge_only_paragraph(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text(
            "# T\n\n[![DOI](https://x/badge.svg)](https://x)\n\nReal description."
        )
        assert parse_readme(readme).summary == "Real description."

    def test_skips_raw_html_block(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text(
            '# T\n\n<p align="center"><img src="logo.png"></p>\n\nReal description.'
        )
        assert parse_readme(readme).summary == "Real description."

    def test_setext_heading_is_title(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("My Title\n========\n\nBody.")
        result = parse_readme(readme)
        assert result.title == "My Title"
        assert result.summary == "Body."

    def test_inline_markup_is_plain_text(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("# T\n\nA **bold** [link](http://x) and `code`.")
        assert parse_readme(readme).summary == "A bold link and code."

    def test_badges_only_readme_has_no_summary(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("# T\n\n[![b](u)](v)")
        assert parse_readme(readme).summary is None


class TestUnusualReadmes:
    """One odd README must never stop a walk over a whole tree."""

    def test_an_impossible_date_is_not_fatal(self, tmp_path):
        """PyYAML raises ValueError here, not YAMLError."""
        readme = tmp_path / "README.md"
        readme.write_text("---\nname: X\ndate: 2025-13-45\n---\n# Title\n\nText.")
        parsed = parse_readme(readme)
        assert (parsed.frontmatter, parsed.title, parsed.summary) == (None, "Title", "Text.")

    def test_a_byte_order_mark_does_not_hide_frontmatter(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_bytes(b"\xef\xbb\xbf---\nname: X\n---\n# Title\n")
        assert parse_readme(readme).frontmatter == {"name": "X"}

    def test_only_a_regular_file_is_read(self, tmp_path):
        from longecho.readme import read_text

        assert read_text(tmp_path) is None

    def test_empty(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("")
        parsed = parse_readme(readme)
        assert (parsed.frontmatter, parsed.title, parsed.summary) == (None, None, None)


class TestOutlineStopsEarly:
    """The title and summary must match what rendering the whole README gives."""

    def test_links_defined_at_the_end_still_resolve(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("# T\n\nSee [the site][1] now.\n\nMore.\n\n[1]: http://example.com\n")
        assert parse_readme(readme).summary == "See the site now."

    def test_a_title_after_the_summary_is_found(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("First words.\n\n## Not it\n\nText.\n\n# Title\n")
        parsed = parse_readme(readme)
        assert (parsed.title, parsed.summary) == ("Title", "First words.")

    def test_a_style_tag_that_runs_on(self, tmp_path):
        """Its text takes in the next block's tags, as in a full render."""
        readme = tmp_path / "README.md"
        readme.write_text("Intro <style>\n.a{}\n\n.b{}\n</style>\n\nText.\n\n# T\n")
        assert parse_readme(readme).summary == "Intro .a{}</p> <p>.b{}"

    def test_raw_html_title(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text('<h1 align="center">Big</h1>\n\nText.\n')
        assert parse_readme(readme).title == "Big"

    def test_a_comment_in_a_code_block_is_not_a_title(self, tmp_path):
        readme = tmp_path / "README.md"
        readme.write_text("```bash\n# not a title\n```\n\nText.\n\n# Title\n")
        assert parse_readme(readme).title == "Title"

    def test_one_readme_leaves_nothing_behind_for_the_next(self, tmp_path):
        """The Markdown parser is reused, so its link definitions must not be."""
        first, second = tmp_path / "a.md", tmp_path / "b.md"
        first.write_text("See [x][1].\n\n[1]: http://example.com\n")
        second.write_text("See [x][1].\n")
        assert parse_readme(first).summary == "See x."
        assert parse_readme(second).summary == "See [x][1]."


class TestPickReadme:
    def test_order(self):
        assert pick_readme(["readme.md", "README.txt", "README.md"]) == "README.md"
        assert pick_readme(["Readme.md", "readme.txt"]) == "readme.txt"
        assert pick_readme(["README.rst", "notes.md"]) is None

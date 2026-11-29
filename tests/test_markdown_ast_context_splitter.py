import contextlib
import io
import json
import unittest
from markdown_ast_context_splitter import MarkdownContextSplitter, SplitterConfigError
from markdown_ast_context_splitter.cli import main


class TestMarkdownAstContextSplitter(unittest.TestCase):
    def test_ignores_headings_inside_fenced_code_blocks(self):
        md = (
            "# Guide\n"
            "## Setup\n"
            "Install dependencies first.\n\n"
            "```bash\n"
            "# This is a bash comment, not H1\n"
            "echo hello\n"
            "```\n"
        )
        chunks = MarkdownContextSplitter(max_tokens=100, min_tokens=1).split(md)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].breadcrumb, "# Guide > ## Setup")
        self.assertTrue(chunks[0].contains_code)
        self.assertIn("# This is a bash comment", chunks[0].text)

    def test_heading_hierarchy_updates_on_pop(self):
        md = (
            "# Part One\n"
            "## Sub A\n"
            "Alpha paragraph with enough words to exceed minimum token threshold cleanly.\n\n"
            "# Part Two\n"
            "Beta paragraph also with enough words to stay independent.\n"
        )
        chunks = MarkdownContextSplitter(max_tokens=50, min_tokens=5).split(md)
        self.assertEqual(len(chunks), 2)
        self.assertEqual(chunks[0].heading_path, ("# Part One", "## Sub A"))
        self.assertEqual(chunks[1].heading_path, ("# Part Two",))

    def test_oversized_paragraph_splits_within_max_tokens(self):
        words = " ".join(f"word{i}" for i in range(40))
        md = f"# Doc\n{words}\n"
        chunks = MarkdownContextSplitter(max_tokens=18, min_tokens=2).split(md)
        self.assertGreaterEqual(len(chunks), 2)
        for c in chunks:
            self.assertLessEqual(c.token_count, 18)
            self.assertTrue(c.text.startswith("# Doc"))

    def test_empty_and_invalid_config(self):
        self.assertEqual(MarkdownContextSplitter().split("   \n\n "), [])
        with self.assertRaises(SplitterConfigError):
            MarkdownContextSplitter(max_tokens=10, min_tokens=20)
        with self.assertRaises(SplitterConfigError):
            MarkdownContextSplitter(max_tokens=0)

    def test_cli_demo_output(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["--max-tokens", "50", "--min-tokens", "5"])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertGreaterEqual(out["chunk_count"], 1)
        self.assertTrue(any(c["contains_code"] for c in out["chunks"]))


if __name__ == "__main__":
    unittest.main()

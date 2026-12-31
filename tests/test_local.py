from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import md_link_check as checker


class FileChecks(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name) / "site"
        self.root.mkdir()
        self.docs = self.root / "docs"
        self.docs.mkdir()
        self.index = self.docs / "intro.md"
        self.target = self.root / "guide 中文.md"
        self.target.write_text("# 简介\n## Run (CLI)!\n## Run (CLI)!\n", encoding="utf-8")

    def check(self, source, status):
        self.index.write_text(source, encoding="utf-8")
        output = StringIO()
        with redirect_stdout(output), patch("md_link_check._request") as network:
            result = checker.main(["--offline", "--root", str(self.root),
                                   "--format", "json", str(self.docs), str(self.index)])
        network.assert_not_called()
        self.assertEqual(result, status)
        return json.loads(output.getvalue())

    def test_unicode_duplicate_headings_and_queries(self):
        result = self.check("[a](../guide%20中文.md?q=x#简介) [b](</guide 中文.md#run-cli-1>)\n"
                            "[external](https://example.com) [mail](mailto:demo@example.org)", 0)
        self.assertEqual(result, [])

    def test_no_escape_and_explicit_locations(self):
        (self.root.parent / "hidden.md").write_text("hello", encoding="utf-8")
        failures = self.check("# Intro\n![image](image(2).png)\n[a](#typo)\n[b](../../hidden.md)", 1)
        self.assertEqual([item["line"] for item in failures], [2, 3, 4])
        self.assertEqual([item["reason"] for item in failures],
                         ["missing file", "missing heading", "outside root"])
        self.assertEqual(failures[0]["url"], "image(2).png")

    def test_code_blocks_do_not_create_links_or_anchors(self):
        result = self.check("~~~md\n# Example\n[x](none)\n~~~\n"
                            "`[b](none)` [ok](#real)\n# Real\n[x](#example)", 1)
        self.assertEqual([item["line"] for item in result], [7])

    def test_stdin_is_relative_to_requested_root(self):
        with patch("sys.stdin", StringIO("[guide](guide%20中文.md#简介)")):
            self.assertEqual(checker.main(["--root", str(self.root), "--offline", "-"]), 0)

    def test_symlinks_must_stay_in_root(self):
        try:
            (self.docs / "away").symlink_to(self.root.parent, target_is_directory=True)
        except OSError:
            self.skipTest("symlinks unavailable")
        self.assertEqual(self.check("[x](away/nonexistent)", 1)[0]["reason"], "outside root")

    def test_bad_paths_are_reported_without_tracebacks(self):
        failures = self.check("[x](%00) [b](%2E%2E/%2e%2e/y) [c](guide.md)", 1)
        self.assertEqual(len(failures), 3)

    def test_request_failures_and_code_examples(self):
        self.assertEqual(checker.extract_links("`[x](https://bad)` [go](https://example.com/a_(b) \"Title\")"),
                         ["https://example.com/a_(b)"])
        with patch("md_link_check._request", side_effect=TimeoutError("slow")):
            self.assertEqual(checker.check_url("https://example.com")[0], 0)

    def test_http_skip_only_matches_loopback_hosts(self):
        self.index.write_text("[a](http://[::1]) [b](https://example.com/localhost) "
                              "[c](http://127.0.0.8/path)", encoding="utf-8")
        self.assertEqual(list(checker.collect_links([self.index], skip_local=True)),
                         ["https://example.com/localhost"])

    def test_missing_input_is_an_argument_error(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as failure:
            checker.main(["--offline", str(self.root / "missing.md")])
        self.assertEqual(failure.exception.code, 2)

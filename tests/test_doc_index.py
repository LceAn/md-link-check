"""Portable handoff and rename checks against a small offline project."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import md_link_check


def write(root, name, body):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def fixture(root):
    write(root, "README.md", "# Start\n[Intro](docs/intro.md?key=NO_ECHO#start)\n[外部](https://example.org/)\n")
    write(root, "docs/intro.md", "# Start\n[Self](#start)\n[Home](../README.md)\n"
          "[Next](next.md#one)\n![Img](/pic.png)\n`[old](removed.md)`\n"
          "[fixed](/docs/intro.md#start)\n")
    write(root, "docs/next.md", "# One\n# One\n[Intro](intro.md)\n[Missing](missing.md)\n"
          "[Invalid](../../NO_ECHO)\n[CSV](../.private/data.csv)\n")
    write(root, "其他/记录.markdown", "# 新建\n[Title](../docs/intro.md)\n[ref][entry]\n\n"
          "[entry]: <../docs/intro.md> \"Read\"\n")
    write(root, "pic.png", "non-markdown")
    write(root, ".private/data.csv", "NO_ECHO")
    write(root, ".vault/index.md", "NO_ECHO")
    write(root, "node_modules/third/README.md", "# NO_ECHO")


class LocalIndex(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        fixture(self.root)

    def index(self):
        from md_doc_index import DocumentIndex
        return DocumentIndex(self.root)

    def test_reference_definitions_are_offline_only_and_checked_once(self):
        text = "# Test\n[Use][id]\n[Again][ID]\n\n[id]: missing.md 'missing'\n" \
               "~~~\n[id]: hidden.md\n~~~\n[link]: https://example.org/\n"
        write(self.root, "ref.md", text)
        reports = md_link_check.check_local([self.root / "ref.md"], self.root)
        self.assertEqual([(r["line"], r["url"]) for r in reports], [(5, "missing.md")])
        self.assertEqual(md_link_check.extract_links(text), [])

    def test_query_is_offline_and_diagnostics_hide_outside_destinations(self):
        with patch("md_link_check._request", side_effect=AssertionError("network")):
            index = self.index()
            self.assertEqual(index.summary()["documents"], 4)
            self.assertEqual(index.search("新建")["items"][0]["file"], "其他/记录.markdown")
            self.assertIn("one-1", index.search("one")["items"][0]["anchors"])
            result = index.issues()
            self.assertEqual(result["total"], 3)
            self.assertEqual({v["reason"] for v in result["items"]},
                             {"missing file", "outside root", "excluded"})
            self.assertNotIn("NO_ECHO", json.dumps(result))
            self.assertEqual(index.issues("docs/intro.md")["total"], 0)

    def test_backlinks_and_paging(self):
        index = self.index()
        links = index.backlinks("docs/intro.md")
        self.assertEqual(links["total"], 5)
        self.assertEqual(links["items"][0]["file"], "README.md")
        self.assertNotIn("NO_ECHO", json.dumps(links))
        page1 = index.backlinks("docs/intro.md", limit=2)
        self.assertEqual(page1["next"], 2)
        page2 = index.backlinks("docs/intro.md", offset=page1["next"])
        self.assertEqual(page1["items"] + page2["items"], links["items"])
        self.assertIsNone(page2["next"])

    def test_preview_preserves_links_that_still_work_and_never_changes_files(self):
        before = sorted((p, p.read_bytes()) for p in self.root.rglob("*") if p.is_file())
        result = self.index().move("docs/intro.md", "手册/新 入口.md")
        hits = result["items"]
        self.assertEqual(len(hits), 6)
        self.assertEqual({item["line"] for item in hits if item["file"] == "docs/intro.md"}, {4, 7})
        next_link = next(h for h in hits if h["line"] == 4 and h["file"] == "docs/intro.md")
        self.assertEqual(next_link["pathOnly"], "../docs/next.md")
        home = next(h for h in hits if h["file"] == "README.md")
        self.assertIn("%20", home["pathOnly"])
        self.assertNotIn("NO_ECHO", json.dumps(result))
        self.assertEqual(before, sorted((p, p.read_bytes()) for p in self.root.rglob("*") if p.is_file()))

    def test_move_report_can_be_applied_without_guessing_columns(self):
        src = "docs/intro.md"
        dst = "手册/新 入口.md"
        multi = "`literal` 🙂 [A](docs/intro.md?x=23#start) [B](<docs/intro.md#start>)\n"
        write(self.root, "two.md", multi)
        index = self.index()
        result = index.move(src, dst)
        self.assertEqual(result["total"], 8)
        hits = [h for h in result["items"] if h["file"] == "two.md"]
        self.assertEqual([h["column"] for h in hits], [multi.index(src) + 1, multi.rindex(src) + 1])
        for hit in reversed(result["items"]):
            filename = self.root / hit["file"]
            lines = filename.read_text("utf-8").splitlines(keepends=True)
            line, col = hit["line"] - 1, hit["column"] - 1
            lines[line] = lines[line][:col] + hit["pathOnly"] + lines[line][col + hit["length"]:]
            write(self.root, hit["file"], "".join(lines))
        (self.root / dst).parent.mkdir()
        (self.root / src).rename(self.root / dst)
        after = self.index()
        self.assertEqual(after.issues()["items"], index.issues()["items"])
        self.assertEqual(after.backlinks(dst)["total"], 7)
        self.assertIn("?x=23#start", (self.root / "two.md").read_text("utf-8"))

    def test_no_missing_link_if_a_file_has_a_percent_sign(self):
        write(self.root, "100%.md", "# Price")
        write(self.root, "percent.md", "[p](100%25.md \"Price\")")
        report = self.index().move("100%.md", "100% done.md")["items"][0]
        self.assertEqual(report["length"], len("100%25.md"))
        self.assertEqual(report["pathOnly"], "100%25%20done.md")

    def test_no_arbitrary_paths_and_no_writing_into_existing_files(self):
        idx = self.index()
        for name in ["../outside.md", ".hidden/a.md", "C:/outside.md", "//host/file.md",
                     "docs\\next.md", "pic.png", "none.md", ".vault/index.md"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                idx.backlinks(name)
        for name in ["README.md", "readme.MD", "pic.png/doc.md", "a/../../file.md",
                     "intro.txt", ".config/doc.md", "/abs.md", "bad?#.md", "CON.md"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                idx.move("docs/intro.md", name)
        for page in [dict(limit=0), dict(offset=-1), dict(limit=51)]:
            with self.assertRaises(ValueError):
                idx.issues(**page)

    def test_directory_symlink_does_not_leave_snapshot(self):
        try:
            (self.root / "escape").symlink_to(self.root.parent, target_is_directory=True)
        except OSError:
            self.skipTest("symbolic links unavailable")
        write(self.root, "sample.md", "[no](escape/private.md)")
        idx = self.index()
        self.assertEqual(idx.issues("sample.md")["items"][0]["reason"], "excluded")
        with self.assertRaises(ValueError):
            idx.move("sample.md", "escape/new.md")

    def test_size_limits_fail_visibly(self):
        from md_doc_index import DocumentIndex
        with patch("md_doc_index.MAX_TEXT", 15), self.assertRaises(ValueError):
            DocumentIndex(self.root)

    def test_cli_reuses_the_same_index(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = md_link_check.main(["--offline", str(self.root), "--backlinks", "docs/intro.md",
                                     "--move-to", "手册/新 入口.md", "--format", "json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue()), self.index().move("docs/intro.md", "手册/新 入口.md"))
        for opts in [["--backlinks", "README.md"], ["--offline", "--move-to", "a.md"]]:
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
                md_link_check.main([str(self.root), *opts])
            self.assertEqual(err.exception.code, 2)


if __name__ == "__main__":
    unittest.main()

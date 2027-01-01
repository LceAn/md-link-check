# md-link-check

> Zero-dependency Markdown link checker for CI.

[![CI](https://github.com/LceAn/md-link-check/actions/workflows/test.yml/badge.svg)](https://github.com/LceAn/md-link-check/actions/workflows/test.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg)](#quick-start)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

English · [简体中文](README.zh-CN.md)

`md-link-check` checks HTTP links in CI and local documents, images and headings offline. Before reorganizing a repository, find pages pointing to a file and preview which paths a move will break. The core CLI only uses the Python standard library.

## Offline documentation checks

Run `python md_link_check.py --offline --root . README.md README.zh-CN.md` before committing. Pass a directory to include nested Markdown files. Add `--format json` for a list of problems with `file`, `line`, `url` and `reason`. Exit codes are 0 for clean, 1 for broken links and 2 for input errors.

This mode makes no network requests. Relative links resolve from the document. Leading slashes and standard input resolve from the project root. Targets outside the root are reported. Local images, escaped filenames, fragments on ATX headings (`# Heading`), and duplicate heading suffixes are supported. Fenced examples and single-line code spans are skipped. Each single-line link definition is checked once at its definition. Multiline definitions, HTML anchors, Setext headings and custom slug plugins are outside this lightweight parser.

## Before a page move

```bash
python md_link_check.py --offline . --backlinks README.md
python md_link_check.py --offline . --backlinks README.md --move-to docs/overview.md --format json
```

Use one directory as the root. The first command finds explicit references to the page. The second also considers links from the page to other files. Both commands are read-only and exit with 0 on success. Each move hit gives the original file, one-based line and column, original path `length` and proposed `pathOnly`. Count Unicode code points. Retain queries, fragments and titles. Process edits on a line right to left. Use `--limit` (1 to 50, default 20) and pass `next` to `--offset` to continue.

## Optional local MCP

```bash
python -m pip install ".[mcp]"
md-link-check-mcp .
```

Configure the client to launch `md-link-check-mcp` over stdio with one absolute project directory as its argument. Read `docs://workspace/summary` for counts. Use `docs_search` for names and heading slugs, `docs_check` for diagnostics, `docs_backlinks` for references and `docs_move_preview` for a proposed destination. Restart after edits. The client can see relative paths and sample heading slugs. Choose a trusted, stable local copy you are willing to share with it.

Move previews cover resolved paths, including those with broken fragments. Check unresolved links separately. The index uses exact case. It excludes dot names, nonportable names, symlinks, junctions and common dependency or build folders. Select a smaller scope if the tree exceeds 40,000 entries, 2,000 Markdown files, 2 MiB per document, 24 MiB of Markdown, 32,768 characters per line or 100,000 links.

## Features

- Extracts inline links (`[text](https://...)`) from Markdown and checks HTTP(S) destinations by default.
- Strips trailing punctuation (`.,;:!?` and their full-width counterparts) from extracted URLs.
- Deduplicates URLs across all input files, so each unique URL is requested once.
- Sends a `HEAD` request first and falls back to `GET` when a server answers `405` or `501`.
- Optional thread pool for parallel checks via `--workers`.
- Reads from files or from standard input (`-`).
- Reports each broken occurrence as `BROKEN <file>: <url> -> <status> <reason>` on stderr.
- Exits with `0` when every link is reachable and `1` when at least one link is broken.

## Quick Start

Python 3.10 or newer is required. There are no runtime dependencies.

Install from a source checkout:

```bash
python -m pip install .
md-link-check --offline .
```

Or run directly from a source checkout:

```bash
git clone https://github.com/LceAn/md-link-check.git
cd md-link-check
python md_link_check.py README.md
python md_link_check.py --skip-local --workers 8 README.md README.zh-CN.md
cat README.md | python md_link_check.py -
```

## Usage

```text
python md_link_check.py [options] paths [paths ...]
```

| Argument | Description | Default |
| --- | --- | --- |
| `paths` | One or more Markdown files to scan; use `-` to read from stdin | required |
| `--skip-local` | Skip localhost and loopback IP hosts | off |
| `--timeout` | Per-request timeout in seconds | `8.0` |
| `--user-agent` | `User-Agent` header sent with requests | `md-link-check/0.3` |
| `--workers` | Number of parallel requests; must be at least `1` | `1` |

A link counts as broken when the response status is `400` or higher, or when the request fails at the network level (reported with status `0`). With `--workers 1` requests run serially; with a higher value a thread pool is used.

### CI example

```yaml
- name: Check links
  run: python md_link_check.py --skip-local --workers 8 README.md README.zh-CN.md
```

## Project Structure

```text
md-link-check/
├── md_link_check.py            # CLI and importable helpers
├── md_doc_index.py             # snapshot and move reports
├── md_link_mcp.py              # optional stdio server
├── pyproject.toml              # package metadata, console script, Python >= 3.10
├── Makefile                    # test, build, clean
├── tests/
│   └── test_md_link_check.py   # offline unit tests
├── .github/workflows/test.yml  # CI: unit tests and CLI smoke test
├── CONTRIBUTING.md
├── LICENSE
└── README.md / README.zh-CN.md
```

The module exposes `extract_links`, `check_url`, `collect_links`, `scan` and `main` for reuse as a library.

## Development

```bash
git clone https://github.com/LceAn/md-link-check.git
cd md-link-check
make test
```

| Command | Purpose |
| --- | --- |
| `make test` | Run `python -m unittest discover -s tests -v` |
| `make build` | Build sdist and wheel with `python -m build` (install `pip install -e ".[dev]"` first) |
| `make clean` | Remove `build`, `dist` and `*.egg-info` |

Tests are offline: network calls are replaced with `unittest.mock`, so no external site is contacted. CI runs the same test command on Python 3.10, 3.11, 3.12 and 3.13, then runs `python md_link_check.py --help` as a smoke test.

## Documentation

[Agent and contributor guide](AGENTS.md) · [Changelog](CHANGELOG.md)

- [CONTRIBUTING.md](CONTRIBUTING.md) — development setup and pull request guidelines (in Chinese)

## License

MIT — see [LICENSE](LICENSE).
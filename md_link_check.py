"""Check HTTP(S) links or local Markdown paths and headings. Standard library only."""

from __future__ import annotations

import argparse
import ipaddress
import json
import math
import re
import sys
import urllib.error
import urllib.request
from urllib.parse import unquote, urlsplit
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# Keep offsets for diagnostics while skipping fenced samples and inline code.
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
INLINE = re.compile(r"(`+)([^`]*?)\1")
DESTINATION = re.compile(
    r'\]\(\s*(?:<([^>]+)>|((?:\\.|[^()\\\s]|\([^()\s]*\))+))'
    r'''(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)'''
)
REFERENCE = re.compile(
    r"^ {0,3}\[[^\[\]]+\]:\s*(?:<([^>]+)>|(\S+?))"
    r'''(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?\s*$'''
)
TRAILING_PUNCTUATION = ".,;:!?。，；：！？、"


def _lines(text: str):
    marker = ""
    for number, line in enumerate(text.splitlines(), 1):
        fence = FENCE.match(line)
        if marker:
            if fence and fence[1].startswith(marker) and not line[fence.end():].strip():
                marker = ""
        elif fence:
            marker = fence[1]
        else:
            yield number, line


def _locations(text: str, *, definitions=False):
    """One-based line/column and original destination spelling (including escapes)."""
    for number, line in _lines(text):
        visible = INLINE.sub(lambda m: " " * len(m[0]), line)
        if definitions and (definition := REFERENCE.match(visible)):
            group = 1 if definition[1] else 2
            yield number, definition.start(group) + 1, definition[group]
            continue
        first = visible.find("[")
        if first >= 0:
            for match in DESTINATION.finditer(visible, first + 1):
                group = 1 if match[1] else 2
                yield number, match.start(group) + 1, match[group]


def _destinations(text: str, *, definitions=False):
    for number, _, raw in _locations(text, definitions=definitions):
        yield number, re.sub(r"\\([()])", r"\1", raw)


def extract_links(text: str) -> list[str]:
    return [url.rstrip(TRAILING_PUNCTUATION) for _, url in _destinations(text)
            if url.lower().startswith(("https://", "http://"))]


def _loopback(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").rstrip(".")
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _headings(text: str) -> set[str]:
    anchors: set[str] = set()
    counts: dict[str, int] = {}
    for _, line in _lines(text):
        heading = re.match(r"^ {0,3}#{1,6}\s+(.+)$", line)
        if not heading:
            continue
        title = re.sub(r"\s+#+$", "", heading[1].strip())
        title = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", title)
        slug = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
        candidate = slug
        while candidate in anchors:
            counts[slug] = counts.get(slug, 0) + 1
            candidate = f"{slug}-{counts[slug]}"
        anchors.add(candidate)
    return anchors


def _sources(paths: list[Path]):
    seen: set[Path] = set()
    for item in paths:
        candidates = sorted(p for p in item.rglob("*") if p.is_file() and
                            p.suffix.lower() in (".md", ".markdown") and
                            ".git" not in p.parts) if item.is_dir() else [item]
        for path in candidates:
            if path not in seen:
                seen.add(path)
                yield path


def check_local(paths: list[Path], root: Path) -> list[dict]:
    """Resolve local destinations under root without issuing network requests."""
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("root must be a directory")
    failures = []
    headings: dict[Path, set[str]] = {}
    for path in _sources(paths):
        stdin = str(path) == "-"
        source = root / "<stdin>" if stdin else path.resolve(strict=True)
        if not source.is_relative_to(root):
            raise ValueError(f"{path} is outside root")
        text = sys.stdin.read() if stdin else source.read_text(encoding="utf-8-sig", errors="replace")
        if source not in headings:
            headings[source] = _headings(text)
        for line, raw in _destinations(text, definitions=True):
            reason = ""
            try:
                link = urlsplit(raw)
                if link.scheme or link.netloc:
                    continue
                name, anchor = unquote(link.path), unquote(link.fragment)
                if "\x00" in name or "\\" in name or name.startswith("//") or ":" in name:
                    raise ValueError("invalid path")
                parent = root if name.startswith("/") else source.parent
                target = (parent / name.lstrip("/")).resolve() if name else source
                if not target.is_relative_to(root):
                    reason = "outside root"
                elif target != source and not target.exists():
                    reason = "missing file"
                elif anchor and (target == source or target.suffix.lower() in (".md", ".markdown")):
                    if target not in headings:
                        headings[target] = _headings(target.read_text(encoding="utf-8-sig", errors="replace"))
                    if anchor.lower() not in headings[target]:
                        reason = "missing heading"
            except (OSError, ValueError, RuntimeError):
                reason = "invalid or unreadable path"
            if reason:
                failures.append(dict(file=str(path), line=line, url=raw, reason=reason))
    return failures


def _request(url: str, method: str, timeout: float, user_agent: str):
    request = urllib.request.Request(url, method=method, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status


def check_url(url: str, timeout: float = 8.0, user_agent: str = "md-link-check/0.3") -> tuple[int, str]:
    """Return (status, note). Falls back to GET when a server rejects HEAD."""
    for method in ("HEAD", "GET"):
        try:
            status = _request(url, method, timeout, user_agent)
            return status, "ok" if method == "HEAD" else "HEAD rejected; checked with GET"
        except urllib.error.HTTPError as exc:
            exc.close()
            if method == "HEAD" and exc.code in (405, 501):
                continue
            return exc.code, str(exc.reason)
        except (OSError, ValueError) as exc:
            return 0, str(getattr(exc, "reason", exc))
    raise AssertionError("unreachable")


def collect_links(paths: list[Path], skip_local: bool = False) -> dict[str, list[str]]:
    """Map each URL to the files it appears in, deduplicated globally."""
    locations: dict[str, list[str]] = {}
    for item in paths:
        text = sys.stdin.read() if str(item) == "-" else item.read_text(encoding="utf-8", errors="replace")
        for url in extract_links(text):
            if skip_local and _loopback(url):
                continue
            if str(item) not in locations.setdefault(url, []):
                locations[url].append(str(item))
    return locations


def scan(paths: list[Path], skip_local: bool = False, timeout: float = 8.0,
         user_agent: str = "md-link-check/0.3", workers: int = 1) -> int:
    locations = collect_links(paths, skip_local)
    broken = 0

    def report(url: str, status: int, reason: str) -> None:
        for origin in locations[url]:
            print(f"BROKEN {origin}: {url} -> {status} {reason}", file=sys.stderr)

    if workers <= 1:
        for url in locations:
            status, reason = check_url(url, timeout, user_agent)
            if status >= 400 or status == 0:
                broken += 1
                report(url, status, reason)
        return broken

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(check_url, url, timeout, user_agent): url
            for url in locations
        }
        for future in as_completed(futures):
            url = futures[future]
            status, reason = future.result()
            if status >= 400 or status == 0:
                broken += 1
                report(url, status, reason)
    return broken


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check Markdown links online or offline")
    parser.add_argument("paths", nargs="+", type=Path, help="Markdown files to scan; use - for stdin")
    parser.add_argument("--skip-local", action="store_true", help="skip localhost and 127.0.0.1 links")
    parser.add_argument("--timeout", type=float, default=8.0, help="per-request timeout in seconds")
    parser.add_argument("--user-agent", default="md-link-check/0.3", help="User-Agent header for requests")
    parser.add_argument("--workers", type=int, default=1, help="parallel requests; 1 keeps serial behaviour")
    parser.add_argument("--offline", action="store_true", help="only check local files and Markdown headings")
    parser.add_argument("--root", type=Path, help="offline project root (default: working directory)")
    parser.add_argument("--format", choices=("text", "json"), help="offline diagnostics (default: text)")
    parser.add_argument("--backlinks", metavar="PAGE", help="show local links to PAGE under one offline directory")
    parser.add_argument("--move-to", metavar="NEW", help="preview path changes for a move, never edit files")
    parser.add_argument("--offset", type=int, help="skip this many results in a backlinks or move report")
    parser.add_argument("--limit", type=int, help="limit a backlinks or move report to 1-50 results (default: 20)")
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be finite and positive")
    try:
        if args.backlinks is not None:
            if not args.offline or len(args.paths) != 1 or args.root or not args.paths[0].is_dir():
                parser.error("--backlinks needs --offline and one directory as the root (omit --root)")
            try:
                from md_doc_index import DocumentIndex
            except ModuleNotFoundError:
                parser.error("copy md_doc_index.py alongside this script for --backlinks")
            index = DocumentIndex(args.paths[0])
            page = {k: v for k, v in vars(args).items() if k in ("limit", "offset") and v is not None}
            result = (index.move(args.backlinks, args.move_to, **page) if args.move_to is not None
                      else index.backlinks(args.backlinks, **page))
            if args.format == "json":
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                for hit in result["items"]:
                    replacement = " -> " + hit["pathOnly"] if "pathOnly" in hit else ""
                    print(f"{hit['file']}:{hit['line']}:{hit['column']}{replacement}")
                suffix = f"; continue with --offset {result['next']}" if result["next"] is not None else ""
                print(f"{result['total']} matches{suffix}")
            return 0
        if any(value is not None for value in (args.move_to, args.offset, args.limit)):
            parser.error("--move-to, --limit and --offset require --backlinks")
        if args.offline:
            failures = check_local(args.paths, args.root or Path.cwd())
            if args.format == "json":
                print(json.dumps(failures, ensure_ascii=False, indent=2))
            else:
                for row in failures:
                    print(f"BROKEN {row['file']}:{row['line']}: {row['url']} -> {row['reason']}", file=sys.stderr)
            return int(bool(failures))
        if args.root or args.format:
            parser.error("--root and --format require --offline")
        return 1 if scan(args.paths, args.skip_local, args.timeout, args.user_agent, args.workers) else 0
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())

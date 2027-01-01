"""One bounded local Markdown snapshot for impact reports and the optional MCP server."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import posixpath
import re
import stat
from urllib.parse import quote, unquote, urlsplit

from md_link_check import _headings, _locations

MAX_TEXT = 2 * 1024 * 1024
MAX_TOTAL = 24 * 1024 * 1024
MAX_FILES = 2000
MAX_ENTRIES = 40000
MAX_LINKS = 100000
SKIP = {"node_modules", "vendor", "__pycache__", "venv", "dist", "build", "site-packages"}
DEVICE = re.compile(r"^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)", re.I)
UNSAFE = re.compile(r'[\x00-\x1f\x7f<>:"\\|?*#]')


def _portable(part):
    return (0 < len(part) <= 255 and not part.startswith(".") and not part.endswith((" ", "."))
            and part.casefold() not in SKIP and not DEVICE.match(part) and not UNSAFE.search(part))


def _markdown(name):
    return name.lower().endswith((".md", ".markdown"))


def _resolve(source, path):
    """Use the snapshot's POSIX paths only. Never consult the OS for a link."""
    if not path:
        return source
    if len(path) > 4096 or "\\" in path or ":" in path or "\x00" in path or path.startswith("//"):
        raise ValueError("invalid path")
    parts = [] if path.startswith("/") else source.split("/")[:-1]
    for part in path.split("/"):
        if part == "..":
            if not parts:
                raise ValueError("outside root")
            parts.pop()
        elif part not in ("", "."):
            if not _portable(part):
                raise ValueError("excluded")
            parts.append(part)
    return "/".join(parts)


def _page(rows, offset=0, limit=20):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Use offset >= 0 and limit between 1 and 50")
    end = offset + limit
    return {"total": len(rows), "offset": offset, "next": end if end < len(rows) else None,
            "items": rows[offset:end]}


@dataclass(frozen=True)
class Link:
    file: str
    line: int
    column: int
    length: int
    path: str
    target: str


class DocumentIndex:
    """Capture the visible tree once. Rebuild after edits to see new links."""

    def __init__(self, root: Path):
        root = Path(root).resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Choose one documentation directory")
        self.files = set()
        self.directories = {""}
        self.omitted = set()
        self.anchors = {}
        self.links = []
        self.failures = []
        self._inventory(root)
        self._paths = {p.casefold() for p in self.files | self.directories | self.omitted}
        total = 0
        links = []
        for name in sorted(self.files):
            if not _markdown(name):
                continue
            with (root / name).open("rb") as handle:
                blob = handle.read(MAX_TEXT + 1)
            total += len(blob)
            if len(blob) > MAX_TEXT or total > MAX_TOTAL or len(self.anchors) >= MAX_FILES:
                raise ValueError("Documentation limit reached. Choose a smaller directory")
            text = blob.decode("utf-8-sig", errors="replace")
            if any(len(line) > 32768 for line in text.splitlines()):
                raise ValueError("A Markdown line exceeds 32768 characters")
            self.anchors[name] = _headings(text)
            for line, column, url in _locations(text, definitions=True):
                if len(links) >= MAX_LINKS:
                    raise ValueError("Link limit reached. Choose a smaller directory")
                links.append((name, line, column, url))
        for source, line, column, url in links:
            self._record(source, line, column, url)

    def _inventory(self, root):
        count = 0
        pending = [""]
        while pending:
            directory = pending.pop()
            with os.scandir(root / directory) as entries:
                for entry in entries:
                    count += 1
                    if count > MAX_ENTRIES:
                        raise ValueError("Directory limit reached. Choose a smaller directory")
                    name = posixpath.join(directory, entry.name)
                    if not _portable(entry.name) or len(name) > 512:
                        self.omitted.add(name)
                        continue
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        self.omitted.add(name)
                    elif stat.S_ISDIR(info.st_mode):
                        self.directories.add(name)
                        pending.append(name)
                    elif stat.S_ISREG(info.st_mode):
                        self.files.add(name)
                    else:
                        self.omitted.add(name)

    def _record(self, source, line, column, raw):
        issue = {"file": source, "line": line, "column": column}
        try:
            url = urlsplit(raw)
            if url.scheme or url.netloc:
                return
            path = unquote(re.sub(r"\\([()])", r"\1", url.path))
            target = _resolve(source, path)
        except ValueError as exc:
            message = str(exc)
            issue["reason"] = message if message in ("outside root", "excluded") else "invalid path"
        else:
            if target not in self.files and target not in self.directories:
                prefix = target.split("/")
                blocked = any("/".join(prefix[:i]) in self.omitted for i in range(1, len(prefix) + 1))
                issue["reason"] = "excluded" if blocked else "missing file"
            else:
                if path:
                    self.links.append(Link(source, line, column, len(url.path), path, target))
                if not url.fragment or target not in self.anchors or unquote(url.fragment).lower() in self.anchors[target]:
                    return
                issue["reason"] = "missing heading"
        self.failures.append(issue)

    def _known(self, name):
        if name not in self.anchors:
            raise ValueError("Choose an indexed page from the search results")

    def summary(self):
        return {"documents": len(self.anchors), "issues": len(self.failures),
                "resolvedPaths": len(self.links), "excludedEntries": len(self.omitted)}

    def search(self, query="", offset=0, limit=20):
        if len(query) > 180:
            raise ValueError("Shorten the search term")
        term = query.strip().casefold()
        rows = []
        for name, anchors in self.anchors.items():
            matches = sorted(a for a in anchors if term in a.casefold())
            if term in name.casefold() or matches:
                sample = matches or sorted(anchors)
                rows.append({"file": name, "anchors": [a[:120] for a in sample[:10]],
                             "anchorCount": len(anchors)})
        return _page(rows, offset, limit)

    def issues(self, file=None, offset=0, limit=20):
        if file is not None:
            self._known(file)
        return _page([i for i in self.failures if file is None or i["file"] == file], offset, limit)

    def backlinks(self, file, offset=0, limit=20):
        self._known(file)
        return _page([{"file": link.file, "line": link.line, "column": link.column} for link in self.links
                      if link.target == file], offset, limit)

    def move(self, file, destination, offset=0, limit=20):
        self._known(file)
        parts = destination.split("/")
        if (not _markdown(destination) or len(destination) > 512 or
                not all(_portable(p) for p in parts) or destination.casefold() in self._paths):
            raise ValueError("Choose a new, portable Markdown path relative to the root")
        for i in range(1, len(parts)):
            parent = "/".join(parts[:i])
            if parent.casefold() in self._paths and parent not in self.directories:
                raise ValueError("The new parent collides with an existing entry")

        rows = []
        for link in self.links:
            if file not in (link.file, link.target):
                continue
            source = destination if link.file == file else link.file
            target = destination if link.target == file else link.target
            try:
                if _resolve(source, link.path) == target:
                    continue
            except ValueError:
                pass  # Moving a page closer to the root can invalidate a ../ link.
            path = ("/" + target if link.path.startswith("/") else
                    posixpath.relpath(target or ".", posixpath.dirname(source) or "."))
            if link.path.endswith("/") and not path.endswith("/"):
                path += "/"
            rows.append({"file": link.file, "line": link.line, "column": link.column,
                         "length": link.length, "pathOnly": quote(path, safe="/-._~")})
        return _page(rows, offset, limit)

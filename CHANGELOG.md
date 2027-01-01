# Changelog

## 0.3.0

- Find backlinks and preview a page move, including outgoing paths that change. Use JSON for one-based positions, lengths and replacement paths. Files stay untouched.
- Check single-line link definitions once at their original line in offline mode. HTTP extraction continues to use inline links only.
- Offer four optional read-only MCP tools over stdio. The standard CLI keeps its dependency-free runtime.
- Keep tests out of installed packages. Exercise the wheel entry points in CI.

## 0.2.0

- Added offline checks for local links, images and Markdown headings with JSON diagnostics.

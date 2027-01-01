# Working on md-link-check

## Pick the smallest interface

For an existing repository, start with `python md_link_check.py --offline --root . README.md`.
Use `--offline . --backlinks README.md --move-to docs/overview.md --format json` before moving a page.
No network access is needed. Ask the caller to select a trusted project directory for the optional local MCP server.
Keep the selected root narrow. Filenames and headings can contain sensitive or misleading text.

## Read a move report

1. Resolve the exact existing file with `docs_search`. Check `docs_check` for unresolved references first.
2. Use `docs_move_preview` with one new root-relative Markdown path. Follow `next` as the next offset until null.
3. Inspect each hit in its **original** file. Columns and lines start at one. Count Unicode code points, including tabs as one. `length` counts the original path only. Preserve the query, fragment, angle brackets and title. Process multiple replacements on a line from right to left. Do not apply a stale snapshot.
4. With an authorized move, check both the incoming and outgoing links in the edited tree. Restart the server after edits and compare the issue lists. Review relative paths outside indexed Markdown separately.

## Change the tool

Keep `md_link_check.py` usable alone for HTTP and local diagnostics. Only the impact report imports `md_doc_index.py`.
Only `md_link_mcp.py` depends on the optional SDK. The server must never fetch a URL, select a new root, mutate documents or return full document contents.
Use a temporary directory and mocked HTTP responses. Run `make test` and check local documentation.
For changes to the server, install `python -m pip install -e ".[mcp]"` and run the suite again. Verify packaging with `python -m build`.

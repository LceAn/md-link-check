"""Optional real stdio client/server round trip on a temporary documentation tree."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

from test_doc_index import fixture, write

SERVER = Path(__file__).resolve().parents[1] / "md_link_mcp.py"


@unittest.skipUnless(importlib.util.find_spec("mcp"), "optional mcp package")
class DocumentationService(unittest.IsolatedAsyncioTestCase):
    async def test_read_only_snapshot(self):
        self.assertTrue(SERVER.exists())
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name) / "手册"
        fixture(root)
        server = StdioServerParameters(command=sys.executable, args=["-B", str(SERVER), str(root)])
        async with stdio_client(server) as (rx, tx), ClientSession(rx, tx) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            self.assertEqual({t.name for t in tools},
                             {"docs_search", "docs_check", "docs_backlinks", "docs_move_preview"})
            for tool in tools:
                self.assertTrue(tool.annotations.readOnlyHint)
                self.assertFalse(tool.annotations.openWorldHint)
                self.assertFalse(tool.inputSchema["additionalProperties"])
            info = json.loads((await client.read_resource("docs://workspace/summary")).contents[0].text)
            self.assertEqual(info["documents"], 4)
            self.assertEqual(info["issues"], 3)

            async def call(name, **arguments):
                result = await client.call_tool(name, arguments)
                self.assertFalse(result.isError, result.content)
                self.assertNotIn("NO_ECHO", str(result.content))
                self.assertNotIn(str(root), str(result.content))
                return result.structuredContent

            intro = "docs/intro.md"
            write(root, "changed.md", "# changed")
            self.assertEqual((await call("docs_search"))["total"], 4)
            self.assertEqual((await call("docs_search", query="新建"))["total"], 1)
            self.assertEqual((await call("docs_check", file=intro))["total"], 0)
            self.assertEqual((await call("docs_check"))["total"], 3)
            self.assertEqual((await call("docs_check", limit=1))["next"], 1)
            self.assertEqual((await call("docs_backlinks", file=intro, offset=4))["total"], 5)
            move = await call("docs_move_preview", file=intro, destination="手册/新 入口.md")
            self.assertEqual(move["total"], 6)
            self.assertTrue((root / intro).is_file())
            self.assertFalse((root / "手册").exists())

            for tool, extra in [
                ("docs_check", {"root": ".."}), ("docs_check", {"file": "../README.md"}),
                ("docs_backlinks", {"file": ".vault/index.md"}),
                ("docs_search", {"limit": 100}), ("docs_search", {"limit": True}),
                ("docs_move_preview", {"file": intro, "destination": "//other/project.md"}),
                ("docs_move_preview", {"file": intro, "destination": "README.md"}),
            ]:
                result = await client.call_tool(tool, extra)
                self.assertTrue(result.isError)
                self.assertNotIn(str(root), str(result.content))

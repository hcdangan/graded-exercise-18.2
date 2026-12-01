"""Integration check for the default-off EXTRA_CORPUS_DIR source (stretch 10.4).

Spawns the real MCP stdio server with a temporary local notes folder.  Skipped when
the MCP SDK is unavailable.
"""
import asyncio
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(importlib.util.find_spec("mcp") is not None, "MCP SDK not installed")
class TestExtraCorpus(unittest.TestCase):
    def test_extra_resource_listed_and_searchable(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with tempfile.TemporaryDirectory() as tmp:
            notes = Path(tmp) / "notes.md"
            notes.write_text(
                "# Local notes\n\nThe quokka migration pilot reduced harbor queue times by 12 percent.\n",
                encoding="utf-8",
            )
            env = {**os.environ, "EXTRA_CORPUS_DIR": tmp}

            async def main() -> None:
                params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py")], env=env)
                async with stdio_client(params) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        resources = await session.list_resources()
                        uris = [str(resource.uri) for resource in resources.resources]
                        self.assertIn("corpus://extra/notes", uris)
                        result = await session.call_tool("search_corpus", {"query": "quokka migration harbor", "limit": 5})
                        self.assertFalse(result.isError)
                        text = "".join(getattr(item, "text", "") for item in result.content)
                        self.assertIn("EX01", text)

            asyncio.run(main())


if __name__ == "__main__":
    unittest.main()

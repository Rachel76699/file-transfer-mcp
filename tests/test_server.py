"""Runs only when the mcp package is installed."""

import asyncio
import unittest

try:
    import mcp
    HAVE_MCP = True
except ImportError:
    HAVE_MCP = False


EXPECTED = {
    "upload_file",
    "upload_multiple_files",
    "upload_folder",
    "send_transfer",
    "get_transfer_link",
    "get_transfer_status",
}


@unittest.skipUnless(HAVE_MCP, "mcp SDK not installed")
class ServerTests(unittest.TestCase):

    def test_all_six_tools_registered_with_schemas(self):
        from file_transfer_mcp.server import mcp as server

        tools = asyncio.run(server.list_tools())

        self.assertEqual(
            {tool.name for tool in tools},
            EXPECTED,
        )

        for tool in tools:
            self.assertTrue(tool.description)
            self.assertEqual(
                tool.inputSchema["type"],
                "object",
            )

    def test_errors_become_tool_results_not_exceptions(self):
        from file_transfer_mcp import server

        server.get_service.cache_clear()

        out = asyncio.run(
            server._run("status", "does-not-exist")
        )

        self.assertFalse(out["ok"])
        self.assertIn("error", out)


if __name__ == "__main__":
    unittest.main()
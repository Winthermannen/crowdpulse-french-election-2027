"""Run the server over stdio: `python -m mcp_server`."""

import logging

from mcp_server.server import create_server

if __name__ == "__main__":
    # Logs go to stderr, where a dry run shows its email. stdout carries the MCP protocol.
    logging.basicConfig(level=logging.INFO)
    create_server().run(show_banner=False)

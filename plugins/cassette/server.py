"""Start the Cassette MCP server (stdio) from the Claude Code plugin folder.

Claude Code launches this file through ``uv run`` with the locked environment in this folder (see .mcp.json). ``uv`` runs it
with the plugin folder as the working directory, so move to the user's project first: the tools resolve relative paths
against the working directory. The ``cassette`` package imported below is the copy in ./cassette (scripts/build_plugin_bundle.py).
"""

import os
from pathlib import Path

project = os.environ.get("CLAUDE_PROJECT_DIR")
if project and Path(project).is_dir():
    os.chdir(project)

from cassette.mcp_server import main  # noqa: E402

main([])

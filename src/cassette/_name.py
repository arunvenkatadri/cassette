"""The single place the project's name lives.

Everything user-facing (CLI program name, MCP server name, provenance
manifests, AnnData ``uns`` key) reads from here. A rename touches this file
plus the distribution/import/script names in ``pyproject.toml`` and the
``src/cassette`` directory.
"""

NAME = "cassette"
"""Command, MCP server and identifier name."""

DISPLAY_NAME = "Cassette"
"""Name used in prose and reports."""

DISTRIBUTION = "cassette-bio"
"""PyPI distribution name (``pip install cassette-bio``)."""

SLUG = NAME
"""Identifier-safe form, used for AnnData ``uns`` keys and JSON keys."""

MANIFEST_SUFFIX = ".provenance.json"
"""Suffix appended to an exported file to name its provenance manifest."""

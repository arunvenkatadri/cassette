# Security policy

## Reporting a vulnerability

Please report security problems privately, not in a public issue. Use GitHub's private vulnerability reporting:
open the [Security tab](https://github.com/arunvenkatadri/cassette/security/advisories/new) of the repository and choose
"Report a vulnerability". The report is visible only to the repository maintainers. Include the version (`cassette --version`),
what you did, what you expected and what happened. This is a volunteer project: we will respond as soon as we can and tell you what we plan to do.

## Supported versions

Cassette is alpha software (0.1.x). Only the latest release receives fixes.

## What to know before you run it

- **The MCP server has no sandbox.** `cassette mcp` (and `cassette-mcp`) reads and writes any path its process can reach: the tools
  take file paths from the client, and `export` and `upgrade_design` write files wherever you point them. Run it only for
  agents and clients you trust, and with the file permissions you would give those agents. Overwriting an existing output needs an
  explicit `overwrite` argument (`--force` on the command line).
- Design files, `.h5ad` files and `.provenance.json` manifests are read as data (CSV/TSV, HDF5 via `anndata`, JSON); none of the core
  commands unpickles anything. The experimental benchmark code loads one downloaded pickle (the GenePT embeddings) through a restricted
  unpickler that accepts only numpy arrays and plain containers, and reads its own local trace cache (`data/propose/traces_knowledge.pkl`)
  with `pickle`, so do not put a cache file from an untrusted source there.
- The benchmark scripts download public datasets over HTTPS and check pinned SHA-256 checksums before using them.

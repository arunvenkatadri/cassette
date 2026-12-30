# Privacy notes for the Cassette plugin

- The plugin runs on your computer. It has no server of its own, no account, no analytics and no telemetry.
- It reads the design files and `.h5ad` datasets you point its tools at, and writes the output files you ask for (new splits,
  exports, provenance manifests, upgraded design files) to paths you choose. A provenance manifest records the input and output paths
  you gave it, their SHA-256 checksums, the command line, the software versions and the platform string.
- The tool results (validation reports, comparison notes, split summaries, manifests) are returned to Claude, so they are processed like
  the rest of your conversation under your Claude plan's terms. Do not point it at files whose contents you would not share with Claude.
- The server makes no network connections. `uvx` downloads the `cassette-bio` package and its dependencies from PyPI the first time the server starts.
- Cassette stores nothing outside the files you ask it to write, and keeps no copy of your data.
- It is not directed at children, and it does not process data about people unless your own screen files contain it (donor identifiers,
  for example); that stays in your files.

Questions: open an issue at <https://github.com/arunvenkatadri/cassette/issues>.

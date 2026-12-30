# Privacy notes for the Cassette skills plugin

- The plugin is a set of written instructions for Claude. It has no code, no server of its own, no account, no analytics and no telemetry,
  and it makes no network requests.
- When you use a skill, Claude runs the Cassette command-line tool on your computer. The tool reads the design files and datasets you point
  it at, and writes the output files you ask for (splits, exports, provenance manifests, upgraded or curated design files) to paths you choose.
  A provenance manifest records the input and output paths, their SHA-256 checksums, the command line, the software versions and the
  platform string.
- Whatever the commands print, and what Claude reads from the files they write, is part of your conversation with Claude and is processed under
  the terms of your Claude plan. Do not point the skills at files whose contents you would not share with Claude.
- The plugin stores nothing and keeps no copy of your data. It is not directed at children, and it does not process data about people unless
  your own screen files contain it (donor identifiers, for example); that stays in your files.

Questions: open an issue at <https://github.com/arunvenkatadri/cassette/issues>.

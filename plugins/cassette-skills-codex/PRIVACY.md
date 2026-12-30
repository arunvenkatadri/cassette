# Privacy notes for the Cassette skills plugin (Codex edition)

**What the plugin collects.** Nothing. It is a set of written instructions for Codex. It has no code, no server of its own, no account, no
analytics and no telemetry, and it makes no network requests. It collects no credentials, payment data, health records or government identifiers,
and asks for none.

**What happens when you use a skill.** Codex runs the Cassette command-line tool on your computer. The tool reads the design files and datasets
you point it at, and writes the output files you ask for (splits, exports, provenance manifests, upgraded or curated design files) to paths you
choose. A provenance manifest records the input and output paths, their SHA-256 checksums, the command line, the software versions and the
platform string. Your screen files may contain data about people (donor identifiers, for example); that stays in your files.

**Who receives data.** The plugin sends data to no one. Whatever the commands print, and what Codex reads from the files they write, is part of
your conversation with Codex and is processed under the terms of your Codex plan. Do not point the skills at files whose contents you would not
share.

**Retention and controls.** The plugin stores nothing and keeps no copy of your data. Files the commands write stay where you put them, and you
can delete them at any time. You decide which files a skill may read, and your Codex approval and sandbox settings apply to the commands it runs.

**Children.** The plugin is not directed at children.

Questions: open an issue at <https://github.com/arunvenkatadri/cassette/issues>.

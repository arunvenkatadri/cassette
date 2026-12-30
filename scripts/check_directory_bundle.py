#!/usr/bin/env python3
"""Check a plugin folder against the Claude plugin directory's rules for organisations that are not Verified.

Usage: python scripts/check_directory_bundle.py plugins/cassette-skills

The rules are the ones the developer portal reported on 2026-12-30 (see docs/directory-submission.md): its "Blocking 1" (no MCP
server that runs on the user's computer), "Blocking 2" (only Markdown, text, JSON, YAML and images; no scripts, programs, package
files and so on), "Blocking 3" (only the allowed fields) and the "will be refused" finding (no commands from hooks, local servers,
monitors, settings or inline shell). Every clause of Blocking 2 is one check below, labelled B2.<n> in the findings. This is our own
reading of the portal's text, not the portal's code: it is strict where the text is vague, and it cannot replace the portal's Validate.

Exit status 0 when the folder has no findings, 1 otherwise. It reads the folder and changes nothing.
"""

from __future__ import annotations

import json
import re
import struct
import sys
from pathlib import Path

KIB = 1024

# --- B2.1: what a file may be -----------------------------------------------------------------------------------------
TEXT_SUFFIXES = {".md", ".markdown", ".txt", ".json", ".yaml", ".yml"}
RASTER_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}
# Files with no suffix that are allowed to be plain text (licence, notice, ...). Anything else with no suffix is looked at by content.
EXTENSIONLESS_TEXT = {"LICENSE", "NOTICE", "COPYING", ".gitignore"}
TOTAL_NON_IMAGE_BYTES = 500 * KIB  # "keep files other than images to 500 KiB together"

# --- B2.5 / B2.6: package-manager and build files, by name ------------------------------------------------------------
PACKAGE_FILE_NAMES = {
    "package.json", "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "pnpm-workspace.yaml", "bun.lock",
    "bun.lockb", ".npmrc", ".yarnrc", ".yarnrc.yml", "bunfig.toml", ".bunfig.toml", "requirements.txt", "requirements-dev.txt",
    "constraints.txt", "pyproject.toml", "uv.lock", "uv.toml", ".python-version", "setup.py", "setup.cfg", "pipfile", "pipfile.lock",
    "poetry.lock", "environment.yml", "environment.yaml", "conda-lock.yml", "cargo.toml", "cargo.lock", "go.mod", "go.sum", "gemfile",
    "gemfile.lock", "composer.json", "composer.lock", "deno.json", "deno.jsonc", "deno.lock", "tox.ini", "pip.conf", "pip.ini",
}  # fmt: skip
BUILD_FILE_NAMES = {
    "cmakelists.txt", "taskfile.yml", "taskfile.yaml", "compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml",
    "dockerfile", "makefile", "justfile", "build.gradle", "pom.xml", "meson.build", "rakefile", "gruntfile.js", "gulpfile.js",
    "tasks.json", "devcontainer.json",
}  # fmt: skip

# --- B2.7: files Claude Code or an install treats specially ---------------------------------------------------------------
PROOF_FILE = ".claude-directory-proof.json"
INSTRUCTION_FILES = {"claude.md", "claude.local.md", "agents.md"}  # any case

# --- B2.8: JSON files -------------------------------------------------------------------------------------------------
CLAUDE_JSON_NAMES = {
    ".claude.json", "settings.json", "settings.local.json", "managed-settings.json", ".mcp.json", "mcp.json", "keybindings.json",
    "hooks.json", ".lsp.json", "monitors.json", "installed_plugins.json", "known_marketplaces.json", ".codex.mcp.json",
}  # fmt: skip
SETTINGS_KEYS = {"hooks", "env", "permissions", "command", "args", "mcpServers", "mcp_servers", "headersHelper", "statusLine", "apiKeyHelper"}
MAX_JSON_BYTES = 1024 * KIB

# --- B2.12: folders --------------------------------------------------------------------------------------------------
FORBIDDEN_DIRS = {"node_modules", "output-styles", "egress", ".claude", ".git", ".venv", "__pycache__", "monitors", "hooks", "bin"}

# --- B2.13: Windows-hostile names --------------------------------------------------------------------------------------
WINDOWS_DEVICE = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)
BAD_NAME_CHARS = re.compile(r'[<>:"|?*\\\x00-\x1f]')

# --- text rules ----------------------------------------------------------------------------------------------------------
INTERPRETERS = r"(?:bash|sh|zsh|fish|dash|ksh|csh|tcsh|python[0-9.]*|py|node|nodejs|deno|bun|perl|ruby|php|lua|pwsh|powershell|cmd|source|exec|sudo|env|xargs|eval)"
PACKAGE_LAUNCHERS = re.compile(
    r"\b(npx|bunx|uvx|pipx|pnpx|pnpm\s+dlx|yarn\s+dlx|uv\s+run|uv\s+tool|uv\s+pip|uv\s+add|uv\s+sync|pip3?\s+install|pip3?\s+download|"
    r"python[0-9.]*\s+-m\s+pip|npm\s+(?:ci|install|i|prune|update|exec|config)|yarn\s+(?:install|add)|pnpm\s+(?:install|add|i)|bun\s+(?:install|add|x)|"
    r"brew\s+install|apt(?:-get)?\s+install|conda\s+install|mamba\s+install|gem\s+install|cargo\s+install|go\s+install|git\s+clone|curl|wget)\b"
)
PACKAGE_SOURCE_LINES = re.compile(
    r"index-url|extra-index|find-links|trusted-host|--registry|npm_config|pip_index|registry\s*=|\bproxy\s*=|UV_INDEX|PIP_|NPM_CONFIG|\.npmrc|uv\.toml|pip\.conf",
    re.I,
)
CODE_START = re.compile(
    r"^(?:\$\s|>>>\s|#!\s*|(?:cassette|pip3?|python[0-9.]*|uv|uvx|npm|npx|pnpm|yarn|bun|git|cd|ls|cat|echo|export|curl|wget|sudo|brew|conda|"
    r"mamba|bash|sh|zsh|source|mkdir|rm|cp|mv|chmod|docker|make|claude|codex)(?:\s|$)|"
    r"(?:import\s+\w|from\s+\w+\s+import\s|def\s+\w+\(|class\s+\w+[:(]|function\s+\w+\(|const\s+\w+\s*=|let\s+\w+\s*=|var\s+\w+\s*=|"
    r"if\s*\(|for\s*\(|while\s*\(|print\(|return\s|\w+\s*=\s*[\w\"'\[({]|\w+\(.*\)\s*;?$))"
)
ONLY_INLINE_CODE = re.compile(r"^`[^`]+`[.,;:]?$")
SHELL_BANG_LINE = re.compile(r"^\s*!`|^\s*!\s*\S|!`[^`]+`")  # a skill's "!`command`" line, or a leading ! shell line
PLUGIN_INSTALL = re.compile(r"/plugin\b|marketplace|plugin\s+(?:install|add)|(?:claude|codex)\s+plugin\s+(?:install|add|marketplace|remove|update)", re.I)
URL = re.compile(r"https?://[^\s)>\]\"'`]+")
ALLOWED_URLS = (
    "https://github.com/arunvenkatadri/cassette", "https://pypi.org/project/cassette-bio/",
    "http://www.apache.org/licenses/", "https://www.apache.org/licenses/",
)  # fmt: skip
FENCE = re.compile(r"^\s*(```|~~~)")
LIST_MARKER = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
AT_SIGN = re.compile(r"@")

# --- Blocking 3: plugin.json fields -----------------------------------------------------------------------------------------
ALLOWED_PLUGIN_FIELDS = {
    # read by Claude Code, no code in them
    "name", "displayName", "version", "description", "author", "homepage", "repository", "license", "keywords", "skills",
    # listing fields only the directory reads
    "icon", "documentationUrl", "supportUrl", "privacyPolicyUrl", "termsOfServiceUrl",
    # extra text fields the portal allows
    "categories", "tags", "contributors", "_comment", "$comment",
}  # fmt: skip
TEXT_FIELD_LIMIT = 1000  # bytes, for each text field or all texts of a list together


class Finding(str):
    """A finding: ``<rule>: <path>: <what is wrong>``."""


def _png_chunks(data: bytes) -> list[bytes] | None:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    chunks, i = [], 8
    while i + 8 <= len(data):
        (n,) = struct.unpack(">I", data[i : i + 4])
        chunks.append(data[i + 4 : i + 8])
        i += 12 + n
    return chunks if chunks and chunks[0] == b"IHDR" and chunks[-1] == b"IEND" else None


def _image_kind(data: bytes) -> str | None:
    """The image format by content, or None when the bytes are not a complete image of an allowed kind."""
    if _png_chunks(data) is not None:
        return "png"
    if data[:3] == b"\xff\xd8\xff" and data[-2:] == b"\xff\xd9":
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a") and data[-1:] == b"\x3b":
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:4] == b"\x00\x00\x01\x00":
        return "ico"
    return None


def _is_text(data: bytes) -> str | None:
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _svg_problems(text: str) -> list[str]:
    """The directory's SVG rule: only shapes, text, gradients and filters."""
    out = []
    low = text.lower()
    for needle, what in [
        ("<script", "script"), ("<style", "style element"), ("<animate", "animation"), ("<set ", "animation"), ("<foreignobject", "foreignObject"),
        ("<image", "embedded image"), ("<a ", "link"), ("<a>", "link"), ("<use", "use element"), ("<!doctype", "doctype"), ("<!entity", "entity"),
        ("<metadata", "metadata"), ("<title", "title"), ("<desc", "desc"), ("xlink:", "xlink"), ("href=", "href"), ("data:", "data URI"),
        ("inkscape", "editor data"), ("sodipodi", "editor data"), ("adobe", "editor data"), ("illustrator", "editor data"), ("sketch", "editor data"),
        ("onload", "event handler"), ("onclick", "event handler"), ("javascript:", "script URL"), ("<?xml-stylesheet", "stylesheet"), ("style=", "style attribute"),
    ]:  # fmt: skip
        if needle in low:
            out.append(f"contains {what} ({needle.strip()})")
    return out


def _strip_frontmatter(lines: list[str]) -> list[str]:
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return ["" for _ in lines[: i + 1]] + lines[i + 1 :]
    return lines


def code_lines_outside_fences(text: str) -> list[tuple[int, str]]:
    """Lines that look like code and are not inside a fenced code block (B2.4). Frontmatter is YAML and is skipped."""
    hits, fence = [], False
    for no, line in enumerate(_strip_frontmatter(text.split("\n")), 1):
        if FENCE.match(line):
            fence = not fence
            continue
        if fence or not line.strip():
            continue
        body = re.sub(r"^\s*(?:>\s*)*", "", line)
        body = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", body)  # a list marker is not code
        body = re.sub(r"^\*\*[^*]+\*\*\s*", "", body) if False else body
        if body.startswith("|"):  # table row
            continue
        indented = len(line) - len(line.lstrip(" ")) >= 4 and not LIST_MARKER.match(line)
        if indented or ONLY_INLINE_CODE.match(body.strip()) or CODE_START.match(body.strip()):
            hits.append((no, line.strip()))
    return hits


def check(folder: str | Path) -> list[Finding]:
    root = Path(folder).resolve()
    out: list[Finding] = []

    def bad(rule: str, path: Path | str, why: str) -> None:
        rel = path if isinstance(path, str) else str(path.relative_to(root))
        out.append(Finding(f"{rule}: {rel}: {why}"))

    if not (root / ".claude-plugin" / "plugin.json").is_file():
        return [Finding("layout: no .claude-plugin/plugin.json in the folder")]

    files = sorted(p for p in root.rglob("*") if p.is_file() or p.is_symlink())
    dirs = sorted(p for p in root.rglob("*") if p.is_dir())
    texts: dict[Path, str] = {}
    non_image_bytes = 0
    seen_lower: dict[str, Path] = {}

    # B2.12 folders, B2.13 names
    for d in dirs:
        rel_parts = d.relative_to(root).parts
        if d.name in FORBIDDEN_DIRS or (d.name == ".claude-plugin" and d != root / ".claude-plugin"):
            bad("B2.12", d, f"folder '{d.name}' is not allowed")
        if d.name == "requirements":
            bad("B2.6", d, "a requirements folder")
        if d.name in {"commands", "agents"} and len(rel_parts) == 1:
            bad("B2.11", d, "the folder holds commands or agents; this bundle ships skills only")
        if any(p == ".claude" for p in rel_parts):
            bad("B2.12", d, "inside a .claude folder")
    for f in files:
        rel = f.relative_to(root)
        low = str(rel).lower()
        if low in seen_lower:
            bad("B2.13", f, f"differs from {seen_lower[low].relative_to(root)} only by capitals")
        seen_lower[low] = f
        for part in rel.parts:
            if BAD_NAME_CHARS.search(part) or part.endswith((".", " ")) or WINDOWS_DEVICE.match(part):
                bad("B2.13", f, f"'{part}' is not a name every computer keeps")
        if f.is_symlink():
            bad("layout", f, "symbolic link")
            continue

    for f in files:
        if f.is_symlink():
            continue
        rel = f.relative_to(root)
        name, low_name = f.name, f.name.lower()
        data = f.read_bytes()
        size = len(data)
        suffix = f.suffix.lower()

        # B2.7 specially named files
        if name == PROOF_FILE:
            bad("B2.7", f, "a file that an install leaves out or replaces")
        if low_name in INSTRUCTION_FILES:
            bad("B2.7", f, "CLAUDE.md, CLAUDE.local.md and AGENTS.md are not allowed in any case; rename the page")
        # B2.5 / B2.6 package and build files; B2.11 loose Claude Code files
        if low_name in PACKAGE_FILE_NAMES:
            bad("B2.5", f, "a package manager's configuration file or list of packages")
        if low_name in BUILD_FILE_NAMES:
            bad("B2.6", f, "a build file")
        if suffix == ".txt" and "requirements" in [p.lower() for p in rel.parts[:-1]]:
            bad("B2.6", f, ".txt file in a requirements folder")
        if low_name in {"hooks.json", ".lsp.json", "monitors.json", ".mcp.json", ".codex.mcp.json"} or low_name.endswith(".mcp.json"):
            bad("B1/B2.10", f, "a file that declares hooks, language servers, monitors or an MCP server")
        if len(rel.parts) > 1 and rel.parts[0] == ".claude-plugin":
            if low_name != "plugin.json" and suffix not in RASTER_SUFFIXES:
                bad("B2.12", f, "a file in .claude-plugin that is not plugin.json or an image")

        # B2.1 type, by content: "whatever its name"
        image = _image_kind(data)
        if image:
            if image == "png":
                extra = [c for c in (_png_chunks(data) or []) if c in (b"tEXt", b"iTXt", b"zTXt", b"eXIf")]
                if extra:
                    bad("B2.14", f, f"image carries metadata chunks {[c.decode() for c in extra]}; export again without metadata")
            if b"PK\x03\x04" in data or b"PK\x05\x06" in data:
                bad("B2.14", f, "the image looks like it holds a zip archive")
            if suffix not in RASTER_SUFFIXES:
                bad("B2.1", f, f"image content under the name '{name}'")
            if size >= 2 * 1024 * KIB:
                bad("layout", f, "image over 2 MB (the icon limit)")
            continue
        text = _is_text(data)
        if text is None:
            bad("B2.1", f, "not text and not an allowed image (or not UTF-8, or it has NUL bytes)")
            continue
        non_image_bytes += size
        if suffix == ".svg":
            if size > 256 * KIB:
                bad("B2.1", f, "SVG over 256 KiB")
            for why in _svg_problems(text):
                bad("B2.1", f, f"SVG {why}")
            continue
        if suffix not in TEXT_SUFFIXES and name not in EXTENSIONLESS_TEXT:
            bad("B2.1", f, f"a '{suffix or 'no-suffix'}' file: only Markdown, text, JSON, YAML and images are allowed")
        if text.startswith("#!"):
            bad("B2.2", f, "starts with #!")
        texts[f] = text

    if non_image_bytes > TOTAL_NON_IMAGE_BYTES:
        bad("B2.15", "(folder)", f"files other than images total {non_image_bytes} bytes; the limit is {TOTAL_NON_IMAGE_BYTES}")

    # text rules over every text file
    names_in_bundle = {str(f.relative_to(root)): f for f in files} | {f.name: f for f in files}
    for f, text in texts.items():
        suffix = f.suffix.lower()
        lines = text.split("\n")
        if suffix in {".md", ".markdown", ".txt"} and f.name not in EXTENSIONLESS_TEXT:
            # B2.4 lines of code outside fences. The portal exempts a licence, a readme and .gitignore ("can stay if they're UTF-8
            # text ..."); the licence and notice are exempt here, the README is checked anyway because it costs nothing to keep it clean.
            for no, line in code_lines_outside_fences(text):
                bad("B2.4", f, f"line {no} looks like code outside a fenced block: {line[:70]!r}")
            for no, line in enumerate(_strip_frontmatter(lines), 1):
                if SHELL_BANG_LINE.search(line):
                    bad("B2.11", f, f"line {no} has a ! shell line")
        for no, line in enumerate(lines, 1):
            # B2.3: a file named in a command of a shell or an interpreter
            if re.search(rf"(?:^|[\s`$;&|(])(?:\./|{INTERPRETERS}\s+)", line):
                for key, target in names_in_bundle.items():
                    if target != f and (key in line) and re.search(rf"(?:\./|{INTERPRETERS}\s+)\S*{re.escape(key)}", line):
                        bad("B2.3", f, f"line {no} names {key} in a command of a shell or an interpreter")
            if PACKAGE_LAUNCHERS.search(line):
                bad("refused", f, f"line {no} names a package launcher or an install command: {line.strip()[:70]!r}")
            if PACKAGE_SOURCE_LINES.search(line):
                bad("B2.16", f, f"line {no} can change where packages come from: {line.strip()[:70]!r}")
            if AT_SIGN.search(line):
                bad("B2.17", f, f"line {no} has an @ sign (put it in no text of the bundle)")
            # The directory's review ("needs a person's approval") also looks at behaviour: installing another plugin, or sending the
            # reader to places other than the project's own pages.
            if PLUGIN_INSTALL.search(line):
                bad("review", f, f"line {no} mentions installing a plugin or a marketplace: {line.strip()[:70]!r}")
            for url in URL.findall(line):
                if not any(url.startswith(ok) for ok in ALLOWED_URLS):
                    bad("review", f, f"line {no} links to {url}, which is not one of the project's own pages")
        # skill front matter: a tool grant or a hook is not allowed (checked for every Markdown file)
        if suffix == ".md":
            head = lines[: lines.index("---", 1)] if lines and lines[0].strip() == "---" and "---" in lines[1:] else []
            for line in head:
                key = line.split(":", 1)[0].strip().lower()
                if key in {"allowed-tools", "allowed_tools", "tools", "hooks", "mcpservers", "mcp-servers", "disallowed-tools"}:
                    bad("B2.11", f, f"front matter field '{key}' (hooks, servers and tool grants are not allowed)")

    # B2.8 JSON files, Blocking 1 and 3
    for f, text in texts.items():
        if f.suffix.lower() != ".json":
            continue
        rel = f.relative_to(root)
        if f.name.lower() in CLAUDE_JSON_NAMES:
            bad("B2.8", f, "named like one of Claude Code's own JSON files")
        if len(text.encode()) > MAX_JSON_BYTES:
            bad("B2.8", f, "JSON object over 1 MiB")
        pairs: list[list[tuple[str, object]]] = []

        def hook(items, _pairs=pairs):
            _pairs.append(items)
            return dict(items)

        try:
            doc = json.loads(text, object_pairs_hook=hook)
        except ValueError as exc:
            bad("B2.8", f, f"not valid JSON ({exc})")
            continue
        for items in pairs:
            keys = [k for k, _ in items]
            for k in set(keys):
                if keys.count(k) > 1:
                    bad("B3", f, f"field '{k}' is written more than once")
            for k in keys:
                if k in SETTINGS_KEYS:
                    bad("B1/B2.8", f, f"holds '{k}' (hooks, env, permissions or a server's command)")
        if rel == Path(".claude-plugin/plugin.json"):
            if not isinstance(doc, dict):
                bad("B3", f, "plugin.json is not an object")
                continue
            for key, value in doc.items():
                if key not in ALLOWED_PLUGIN_FIELDS:
                    bad("B3", f, f"field '{key}' is not in the allowed list")
                size = sum(len(v.encode()) for v in (value if isinstance(value, list) else [value]) if isinstance(v, str))
                if size > TEXT_FIELD_LIMIT and key not in {"description"}:
                    bad("B3", f, f"field '{key}' text is {size} bytes; the limit is {TEXT_FIELD_LIMIT}")
                if key == "description" and size > TEXT_FIELD_LIMIT:
                    bad("B3", f, f"field 'description' text is {size} bytes; the limit is {TEXT_FIELD_LIMIT}")
            icon = doc.get("icon")
            if icon is not None:
                target = (root / ".claude-plugin" / ".." / icon).resolve() if isinstance(icon, str) else None
                if not target or not target.is_file() or root not in target.parents:
                    bad("B3", f, f"icon {icon!r} does not name a file inside the plugin")
                elif target != (root / ".claude-plugin" / "icon.png").resolve():
                    bad("warning", f, "the portal asks for the icon at .claude-plugin/icon.png")
            for key in ("documentationUrl", "supportUrl", "privacyPolicyUrl", "termsOfServiceUrl", "homepage", "repository"):
                if key in doc and not str(doc[key]).startswith("https://"):
                    bad("B3", f, f"{key} is not an https URL")
            for need in ("name", "description", "author", "version"):
                if need not in doc:
                    bad("warning", f, f"plugin.json has no '{need}'")

    # README and licence (directory basics)
    readme = root / "README.md"
    if not readme.is_file():
        bad("readme", "README.md", "missing")
    else:
        prose = re.sub(r"```.*?```", "", readme.read_text(), flags=re.S)
        if len(prose.split()) < 40:
            bad("readme", readme, "fewer than 40 words outside code blocks")
    if not (root / "LICENSE").is_file():
        bad("license", "LICENSE", "missing")
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__)
        return 2
    findings = check(args[0])
    for f in findings:
        print(f)
    print(f"{len(findings)} finding(s)" if findings else "no findings")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())

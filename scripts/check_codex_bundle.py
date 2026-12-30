#!/usr/bin/env python3
"""Check a plugin folder against OpenAI's rules for a skills-only plugin submitted to the Codex / ChatGPT plugin directory.

Usage: python scripts/check_codex_bundle.py plugins/cassette-skills-codex [--zip OUT.zip]

The rules are the ones in OpenAI's published documentation, read on 2026-12-30 (sources in docs/directory-submission.md, section "Codex"):
"Upload and submit your plugin" (field reference), "Plugin submission errors" (the error codes, quoted as ``code`` in the findings),
"Package your plugin", "Submit desktop-only plugins" and the plugin guidelines. It is our reading of those pages, not OpenAI's code:
the portal's own checks and its skill scans are the authority, and neither has been run on this folder.

Three kinds of finding, by their prefix:

* a documented error code such as ``plugin_name_format``: a rule the portal states;
* ``house``: a rule this project adds on top, because the edition must hold no local server, no scripts and no package files, no email
  address and nothing that only Claude reads;
* ``layout``: the folder is not shaped like a portable (Agent Plugins) package.

With ``--zip OUT.zip`` a clean folder is also written as the ZIP the portal takes (plugin files at the archive root, fixed timestamps, so
the same folder always gives the same bytes), and the ZIP's own entries are checked against the archive rules.

Exit status 0 when there are no findings, 1 otherwise. It reads the folder and changes nothing except the ZIP you ask for.
"""

from __future__ import annotations

import importlib.util
import json
import re
import struct
import sys
import unicodedata
import zipfile
from pathlib import Path

import yaml

KIB, MIB = 1024, 1024 * 1024
SCHEMA_URL = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"

def _sibling(name: str):
    path = Path(__file__).with_name(name)
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


claude = _sibling("check_directory_bundle.py")  # package and build file names, install-command pattern, PNG chunk reader


# --- documented limits ----------------------------------------------------------------------------------------------------
CATEGORIES = {
    "Productivity", "Creativity", "Developer Tools", "Business & Operations", "Data & Analytics", "Communication",
    "Education & Research", "Security", "Finance", "Healthcare", "Travel", "Entertainment", "Other",
}  # fmt: skip
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
NAME_SUBMIT = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")  # "lowercase letters, numbers, and single hyphens for packages you plan to submit"
HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
MAX_ENTRIES, MAX_DEPTH, MAX_ZIP, MAX_UNPACKED, MAX_MEMBER = 5000, 20, 100 * MIB, 512 * MIB, 100 * MIB

# --- house rules ------------------------------------------------------------------------------------------------------------
TEXT_SUFFIXES = {".md", ".json", ".yaml", ".yml"}
EXTENSIONLESS_TEXT = {"LICENSE", "NOTICE"}
FORBIDDEN_DIRS = {
    "scripts", "bin", "server", "servers", "hooks", "node_modules", ".claude-plugin", ".codex-plugin", ".claude", ".git", ".venv",
    "__pycache__", "src", "lib", "dist", "build",
}  # fmt: skip
FORBIDDEN_FILES = {".mcp.json", "mcp.json", ".codex.mcp.json", ".app.json", "hooks.json", "claude.md", "agents.md"}
FORBIDDEN_MANIFEST_KEYS = {"mcpServers", "mcp_servers", "apps", "hooks", "commands", "agents", "skills", "outputStyles", "lspServers", "userConfig", "dependencies"}
CLAUDE_ONLY_FRONTMATTER = {"argument-hint", "disable-model-invocation", "allowed-tools", "allowed_tools", "model", "hooks", "context", "agent", "user-invocable"}
# What the Claude directory's review flagged ("needs a person's approval"), applied here too: no instruction to install anything, no other plugin
# or marketplace, no fetching, and links only to the project's own pages. The Claude checker's regex and allow-list are reused.
PLUGIN_INSTALL = claude.PLUGIN_INSTALL
URL = claude.URL
ALLOWED_URLS = claude.ALLOWED_URLS
BANNED_COMMAND = re.compile(
    r"pip|pipx|uvx|\buv\b|curl|wget|git clone|brew|conda|npm|marketplace|/plugin|sudo|chmod|crontab|launchctl|~/\.|export \w+=", re.I
)  # a command in a skill's code block that installs, fetches or changes the machine
OTHER_PLUGIN = re.compile(r"plugins/(?!cassette-skills-codex\b)|\bcassette-skills\b(?!-codex)|\bfull plugin\b|\banother plugin\b|\bsibling\b", re.I)
MD_FENCE = re.compile(r"^\s*```")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u2028\u2029\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")




class Finding(str):
    """``<code>: <path>: <what is wrong>``."""


# --- images --------------------------------------------------------------------------------------------------------------------
def image_size(data: bytes, suffix: str) -> tuple[str, int, int] | None:
    """(kind, width, height) by content, or None when the bytes are not a readable image of an allowed kind."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and claude._png_chunks(data) is not None:
        w, h = struct.unpack(">II", data[16:24])
        return "png", w, h
    if data[:3] == b"\xff\xd8\xff":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            (n,) = struct.unpack(">H", data[i + 2 : i + 4])
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                return "jpeg", w, h
            i += 2 + n
        return None
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        tag = data[12:16]
        if tag == b"VP8X":
            return "webp", 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if tag == b"VP8 ":
            w, h = struct.unpack("<HH", data[26:30])
            return "webp", w & 0x3FFF, h & 0x3FFF
        if tag == b"VP8L":
            bits = int.from_bytes(data[21:25], "little")
            return "webp", (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        return None
    if suffix == ".svg":
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return None
        root = re.search(r"<svg\b[^>]*>", text)
        if not root:
            return None
        tag = root.group(0)
        box = re.search(r'viewBox\s*=\s*"\s*[-\d.]+[ ,]+[-\d.]+[ ,]+([\d.]+)[ ,]+([\d.]+)\s*"', tag)
        if box:
            return "svg", int(float(box.group(1))), int(float(box.group(2)))
        w, h = re.search(r'\bwidth\s*=\s*"([\d.]+)"', tag), re.search(r'\bheight\s*=\s*"([\d.]+)"', tag)
        if w and h:
            return "svg", int(float(w.group(1))), int(float(h.group(1)))
        return None
    return None


# --- archive rules (apply to the entries of a ZIP, and to the files of the folder as they would be zipped) ----------------------
def archive_findings(entries: list[tuple[str, int]], where: str = "") -> list[Finding]:
    """``entries`` are (path, uncompressed size) of regular files, as they would appear in the ZIP."""
    out: list[Finding] = []

    def bad(code: str, path: str, why: str) -> None:
        out.append(Finding(f"{code}: {path or where}: {why}"))

    if not entries:
        bad("archive_empty", "", "the archive has no files")
    if len(entries) > MAX_ENTRIES:
        bad("archive_too_many_entries", "", f"{len(entries)} entries; the limit is {MAX_ENTRIES}")
    if sum(size for _, size in entries) > MAX_UNPACKED:
        bad("archive_uncompressed_too_large", "", "unpacked size over 512 MiB")
    seen: dict[str, str] = {}
    for path, size in entries:
        if not path:
            bad("archive_member_path_empty", path, "empty path")
        if path != path.strip():
            bad("archive_member_path_has_outer_whitespace", path, "path begins or ends with whitespace")
        if "\\" in path:
            bad("archive_member_path_has_backslash", path, "use / not backslashes")
        if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
            bad("archive_member_path_absolute", path, "path must be relative to the archive root")
        parts = path.split("/")
        if any(p == "" for p in parts):
            bad("archive_member_path_has_empty_segment", path, "empty path segment")
        if ".." in parts:
            bad("archive_member_path_has_parent_segment", path, "'..' segment")
        if len(parts) > MAX_DEPTH:
            bad("archive_member_path_too_deep", path, f"{len(parts)} segments; the limit is {MAX_DEPTH}")
        if size > MAX_MEMBER:
            bad("archive_member_too_large", path, "entry over 100 MiB")
        key = unicodedata.normalize("NFC", path).casefold()
        if key in seen:
            bad("archive_member_path_normalization_collision", path, f"same as {seen[key]} after case and Unicode normalisation")
        seen[key] = path
    # a path cannot be both a file and a folder
    files = {p for p, _ in entries}
    for p in files:
        parts = p.split("/")
        for i in range(1, len(parts)):
            if "/".join(parts[:i]) in files:
                bad("archive_member_path_type_conflict", p, f"{'/'.join(parts[:i])} is a file and also a folder")
    return out


# --- the folder -----------------------------------------------------------------------------------------------------------------
def _one_line(value: object) -> bool:
    return isinstance(value, str) and "\n" not in value and "\r" not in value


def _text_ok(value: str) -> bool:
    return not CONTROL.search(value)


def _https(value: object, limit: int) -> str | None:
    """None when ``value`` is an acceptable HTTPS URL, else the reason."""
    if not isinstance(value, str) or not value:
        return "must be a non-empty string"
    if len(value) > limit:
        return f"over {limit} characters"
    m = re.match(r"^https://([^/\s?#]+)(?:[/?#]\S*)?$", value)
    if not m:
        return "must be an HTTPS URL with a host"
    if "@" in m.group(1):
        return "must not contain credentials"
    return None


def check(folder: str | Path) -> list[Finding]:
    root = Path(folder).resolve()
    out: list[Finding] = []

    def bad(code: str, path: Path | str, why: str) -> None:
        rel = path if isinstance(path, str) else (str(path.relative_to(root)) or ".")
        out.append(Finding(f"{code}: {rel}: {why}"))

    if not root.is_dir():
        return [Finding(f"plugin_root_missing: {folder}: not a directory")]
    all_paths = sorted(root.rglob("*"))
    files = [p for p in all_paths if p.is_file() and not p.is_symlink()]
    for p in all_paths:
        if p.is_symlink():
            bad("archive_member_type_unsupported", p, "symbolic link; only regular files and directories are allowed")
    entries = [(str(p.relative_to(root)).replace("\\", "/"), p.stat().st_size) for p in files]
    out.extend(archive_findings(entries))

    # --- house rules on names and types
    for p in all_paths:
        if p.is_dir() and p.name in FORBIDDEN_DIRS:
            bad("house", p, f"folder '{p.name}': this edition holds no server, scripts, hooks, build output or other tool's manifest")
        if p.is_dir() and p.name.startswith(".") and p.name != ".":
            bad("house", p, "hidden folder")
    texts: dict[Path, str] = {}
    images: dict[Path, bytes] = {}
    for f in files:
        rel = f.relative_to(root)
        low, suffix = f.name.lower(), f.suffix.lower()
        data = f.read_bytes()
        if low in FORBIDDEN_FILES:
            bad("house", f, "an MCP, app, hook or agent-instruction file; this edition has no local server and no hooks")
        if low in claude.PACKAGE_FILE_NAMES or low in claude.BUILD_FILE_NAMES:
            bad("house", f, "a package-manager or build file")
        if f.name.startswith(".") and f.name not in {".gitignore"}:
            bad("house", f, "hidden file")
        if suffix in IMAGE_SUFFIXES:
            images[f] = data
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            bad("house", f, "not UTF-8 text and not an image (only Markdown, JSON, YAML and PNG/JPEG/WebP/SVG images are allowed)")
            continue
        if b"\x00" in data:
            bad("house", f, "NUL byte")
            continue
        if suffix not in TEXT_SUFFIXES and f.name not in EXTENSIONLESS_TEXT:
            bad("house", f, f"a '{suffix or 'no-suffix'}' file: only Markdown, JSON and YAML text and images are allowed (no code)")
        if text.startswith("#!"):
            bad("house", f, "starts with #!")
        texts[f] = text

    for f, text in texts.items():
        for no, line in enumerate(text.split("\n"), 1):
            if claude.PACKAGE_LAUNCHERS.search(line) or claude.PACKAGE_SOURCE_LINES.search(line):
                bad("house", f, f"line {no} names a package launcher, an install command or a package source: {line.strip()[:70]!r}")
            if EMAIL.search(line):
                bad("house", f, f"line {no} holds an email address")
            if PLUGIN_INSTALL.search(line.replace(SCHEMA_URL, "")):
                bad("house", f, f"line {no} mentions installing a plugin or a marketplace, or points to another plugin: {line.strip()[:70]!r}")
            if OTHER_PLUGIN.search(line):
                bad("house", f, f"line {no} points to another plugin or folder: {line.strip()[:70]!r}")
            if f.suffix.lower() in {".md", ".yaml", ".yml"}:  # the manifest's $schema is a name, not a link anyone follows
                for url in URL.findall(line):
                    if not any(url.startswith(ok) for ok in ALLOWED_URLS):
                        bad("house", f, f"line {no} links to {url}, which is not one of the project's own pages")

    # --- the manifest
    manifest_path = root / "plugin.json"
    if not manifest_path.is_file():
        bad("plugin_manifest_missing", "plugin.json", "a portable package has plugin.json at its root")
        return out
    try:
        doc = json.loads(texts.get(manifest_path, manifest_path.read_text()))
    except ValueError as exc:
        bad("plugin_manifest_json_malformed", manifest_path, str(exc))
        return out
    if not isinstance(doc, dict):
        bad("plugin_manifest_root_not_object", manifest_path, "the manifest must be a JSON object")
        return out
    _manifest(doc, root, bad)

    # --- skills
    skills_dir = root / "skills"
    if not skills_dir.is_dir():
        bad("plugin_runtime_surface_missing", "skills", "a public submission needs at least one valid skill")
    else:
        _skills(skills_dir, str(doc.get("name", "")), root, bad)

    # --- images the manifest names
    for f, data in images.items():
        _image(f, data, bad)

    # --- README, privacy note, licence
    for need in ("README.md", "PRIVACY.md", "TERMS.md", "LICENSE"):
        if not (root / need).is_file():
            bad("house", need, "missing")
    for page in ("README.md", "PRIVACY.md", "TERMS.md"):
        path = root / page
        if path.is_file() and len(re.sub(r"```.*?```", "", path.read_text(), flags=re.S).split()) < 40:
            bad("house", path, "fewer than 40 words outside code blocks")
    return out


def _manifest(doc: dict, root: Path, bad) -> None:
    mp = "plugin.json"
    if doc.get("$schema") != SCHEMA_URL:
        bad("layout", mp, f"'$schema' must be {SCHEMA_URL} (required for the portable format)")
    for key in doc:
        if key in FORBIDDEN_MANIFEST_KEYS:
            bad("house", mp, f"field '{key}': portable packages find skills in skills/ by themselves, and this edition declares no server, hook or app")
        elif key not in {"$schema", "name", "version", "description", "author", "homepage", "repository", "license", "keywords", "extensions"}:
            bad("layout", mp, f"field '{key}' is not one the documentation lists for the portable manifest")
    name = doc.get("name")
    if not isinstance(name, str) or not name:
        bad("plugin_name_missing", mp, "name is required")
    else:
        if len(name) > 64:
            bad("plugin_name_too_long", mp, "name over 64 characters")
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_-]*$", name):
            bad("plugin_name_format", mp, "name must start with an ASCII letter or digit and use only ASCII letters, digits, '_' and '-'")
        elif not NAME_SUBMIT.match(name):
            bad("plugin_name_format", mp, "for a package you submit use lowercase letters, numbers and single hyphens")
    version = doc.get("version")
    if not isinstance(version, str) or not SEMVER.match(version) or len(version) > 64:
        bad("plugin_version_not_semver", mp, "version must be a semantic version such as 1.0.0 (at most 64 characters)")
    desc = doc.get("description")
    if not isinstance(desc, str) or not desc.strip():
        bad("plugin_description_missing", mp, "description is required and must be non-empty")
    elif len(desc) > 1024:
        bad("plugin_description_too_long", mp, f"description is {len(desc)} characters; the limit is 1,024")
    elif not _text_ok(desc):
        bad("plugin_description_character_unsupported", mp, "unsupported control characters")
    author = doc.get("author")
    if not isinstance(author, dict) or not isinstance(author.get("name"), str) or not author["name"].strip():
        bad("plugin_developer_missing", mp, "author.name is required")
    else:
        if len(author["name"]) > 120:
            bad("plugin_author_name_too_long", mp, "author.name over 120 characters")
        if "email" in author:
            bad("house", mp, "author.email: this repository publishes no email address in the bundle")
        if "url" in author and (why := _https(author["url"], 2048)):
            bad("plugin_author_url_not_https", mp, f"author.url {why}")
    for key in ("homepage", "repository"):
        if key in doc and (why := _https(doc[key], 2048)):
            bad("layout", mp, f"{key} {why}")
    kw = doc.get("keywords", [])
    if not isinstance(kw, list) or len(kw) > 25 or not all(isinstance(k, str) and k for k in kw):
        bad("layout", mp, "keywords must be a list of at most 25 non-empty strings")
    if doc.get("license") is not None and not isinstance(doc["license"], str):
        bad("layout", mp, "license must be a string")

    ext = doc.get("extensions")
    if not isinstance(ext, dict) or set(ext) != {"com.openai"} or not isinstance(ext["com.openai"], dict):
        bad("layout", mp, "extensions must hold exactly one namespace, 'com.openai', as an object (the OpenAI settings)")
        return
    oa = ext["com.openai"]
    allowed = {"interface", "onboardingSkill", "publication", "requires_local_executor", "id"}
    for key in oa:
        if key in {"apps", "hooks"}:
            bad("house", mp, f"extensions.com.openai.{key}: not eligible for a public skills-only submission here (app references and hooks are refused)")
        elif key == "review":
            bad("house", mp, "extensions.com.openai.review: test cases and a demo recording are for MCP review; a skills-only plugin omits them")
        elif key not in allowed:
            bad("layout", mp, f"extensions.com.openai.{key} is not a field the documentation lists")
    if oa.get("requires_local_executor") is not True:
        bad(
            "house", mp,
            "extensions.com.openai.requires_local_executor must be true: every skill runs the cassette program on the user's computer, which "
            "the desktop-only page says to declare",
        )  # fmt: skip
    if "onboardingSkill" in oa:
        path = oa["onboardingSkill"]
        if not isinstance(path, str) or not path.startswith("./") or not (root / path).is_file():
            bad("declared_asset_file_missing", mp, f"onboardingSkill {path!r} must be ./-relative and name an included SKILL.md")

    iface = oa.get("interface")
    if not isinstance(iface, dict):
        bad("plugin_interface_wrong_type", mp, "extensions.com.openai.interface must be an object (listing text, links and icons)")
        iface = {}
    CODE = {"displayName": "display_name", "shortDescription": "subtitle", "developerName": "developer_name"}
    limits = {"displayName": 30, "shortDescription": 30, "developerName": 80}
    for key, limit in limits.items():
        v = iface.get(key)
        if not isinstance(v, str) or not v.strip():
            bad(f"submission_{CODE[key]}_required", mp, f"interface.{key} is required")
        elif not _one_line(v) or not _text_ok(v):
            bad(f"submission_{CODE[key]}_character_unsupported", mp, f"interface.{key} must be one line of supported text")
        elif len(v) > limit:
            bad(f"submission_{CODE[key]}_too_long", mp, f"interface.{key} is {len(v)} characters; the limit is {limit}")
    long_desc = iface.get("longDescription")
    if not isinstance(long_desc, str) or not long_desc.strip():
        bad("submission_description_required", mp, "interface.longDescription is required")
    elif len(long_desc) > 4000:
        bad("submission_description_too_long", mp, f"interface.longDescription is {len(long_desc)} characters; the limit is 4,000")
    elif not _text_ok(long_desc):
        bad("submission_description_character_unsupported", mp, "interface.longDescription has unsupported characters")
    if iface.get("category") not in CATEGORIES:
        bad("plugin_category_unknown", mp, f"interface.category must be one of {sorted(CATEGORIES)}")
    caps = iface.get("capabilities")
    if not isinstance(caps, list) or len(caps) > 20 or not all(isinstance(c, str) and c.strip() and _one_line(c) and len(c) <= 120 for c in caps):
        bad("plugin_capability_invalid", mp, "interface.capabilities is required in the Codex format; at most 20 one-line strings of at most 120 characters (use [] for none)")
    for key in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"):
        if key in iface and (why := _https(iface[key], 1024)):
            bad("submission_url_invalid", mp, f"interface.{key} {why}")
    for key in ("privacyPolicyURL", "supportURL"):
        if key not in iface:
            bad("house", mp, f"interface.{key} is optional for a skills-only upload, but the guidelines require a published privacy policy and support contact")
    for key, fname in (("privacyPolicyURL", "PRIVACY.md"), ("termsOfServiceURL", "TERMS.md")):
        if isinstance(iface.get(key), str) and not iface[key].endswith(f"/{fname}"):
            bad("house", mp, f"interface.{key} should point at the {fname} in this folder, as it will be on the main branch")
    if "termsOfServiceURL" not in iface:
        bad("house", mp, "interface.termsOfServiceURL: the docs call it optional for a skills-only plugin, but the portal answered 'Terms of service URL is required' (2026-12-30)")
    prompts = iface.get("defaultPrompt", [])
    if isinstance(prompts, str):
        prompts = [prompts]
    if not isinstance(prompts, list) or len(prompts) > 3:
        bad("plugin_default_prompt_invalid", mp, "interface.defaultPrompt: at most 3 prompts")
    else:
        seen = set()
        for pr in prompts:
            if not isinstance(pr, str) or not pr.strip() or not _one_line(pr) or len(pr) > 128:
                bad("plugin_default_prompt_invalid", mp, f"starter prompt {pr!r} must be non-empty, one line and at most 128 characters")
                continue
            if "@" in pr:
                bad("plugin_default_prompt_mention", mp, f"starter prompt {pr!r} must not contain an @mention")
            norm = " ".join(unicodedata.normalize("NFKC", pr).split()).casefold()
            if norm in seen:
                bad("plugin_default_prompt_duplicate", mp, f"starter prompt {pr!r} is repeated")
            seen.add(norm)
    for key in ("brandColor", "brandColorDark"):
        if key in iface and not (isinstance(iface[key], str) and HEX_COLOR.match(iface[key])):
            bad("layout", mp, f"interface.{key} must be #RRGGBB")
    for key in ("composerIcon", "logo", "composerIconDark", "logoDark"):
        if key not in iface:
            if key in ("composerIcon", "logo"):
                bad(f"plugin_{'logo' if key == 'logo' else 'composer_icon'}_path_missing", mp, f"interface.{key} is required and must reference a square image")
            continue
        path = iface[key]
        if not isinstance(path, str) or not path.strip():
            bad("declared_asset_path_empty", mp, f"interface.{key} must be a non-empty path")
        elif not path.startswith("./"):
            bad("branding_asset_path_missing_root_prefix", mp, f"interface.{key} {path!r} must start with ./")
        elif ".." in path.split("/") or not (root / path).resolve().is_relative_to(root):
            bad("declared_asset_path_unsafe", mp, f"interface.{key} {path!r} must stay inside the plugin")
        elif not (root / path).is_file():
            bad("declared_asset_file_missing", mp, f"interface.{key} {path!r} names a file that does not exist")
        elif Path(path).suffix.lower() not in IMAGE_SUFFIXES:
            bad("image_file_format_unsupported", mp, f"interface.{key} {path!r} must end in .png, .jpg, .jpeg, .webp or .svg")

    pub = oa.get("publication", {})
    if not isinstance(pub, dict):
        bad("layout", mp, "publication must be an object")
    else:
        countries = pub.get("countries")
        if countries is not None and not (isinstance(countries, list) and all(isinstance(c, str) and re.fullmatch(r"[A-Z]{2}", c) for c in countries)):
            bad("layout", mp, "publication.countries must be a list of uppercase two-letter country codes")
        for loc, tr in (pub.get("translations") or {}).items():
            if not loc or not isinstance(tr, dict):
                bad("layout", mp, "publication.translations: each locale needs a non-empty key and an object")
                continue
            sub, d = tr.get("subtitle"), tr.get("description")
            if sub is not None and (not _one_line(sub) or len(sub) > 30 or not sub.strip()):
                bad("layout", mp, f"translation {loc} subtitle must be one line of at most 30 characters")
            if d is not None and (len(d) > 4000 or not d.strip()):
                bad("layout", mp, f"translation {loc} description must be non-empty and at most 4,000 characters")
        if "release_notes" in pub and not isinstance(pub["release_notes"], str):
            bad("layout", mp, "publication.release_notes must be a string")


def _skills(skills_dir: Path, plugin_name: str, root: Path, bad) -> None:
    names: dict[str, Path] = {}
    n_valid = 0
    for child in sorted(skills_dir.iterdir()):
        if child.is_file() or child.is_symlink():
            bad("skill_file_ignored", child, "files directly under skills/ are not imported as skills")
            continue
        if child.name.startswith("."):
            bad("skill_directory_hidden", child, "skill directory names must not begin with '.'")
            continue
        md = child / "SKILL.md"
        if not md.is_file():
            bad("skill_manifest_missing", child, "a skill directory must contain SKILL.md")
            continue
        for nested in child.rglob("SKILL.md"):
            if nested != md:
                bad("skill_manifest_nested", nested, "each skill directory must be an immediate child of skills/")
        try:
            text = md.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            bad("skill_manifest_invalid_utf8", md, "SKILL.md must be valid UTF-8")
            continue
        if not text.startswith("---\n"):
            bad("skill_frontmatter_missing", md, "SKILL.md must start with YAML front matter between --- lines")
            continue
        end = text.find("\n---\n", 3)
        if end < 0 and not text.rstrip().endswith("\n---"):
            bad("skill_frontmatter_unclosed", md, "front matter must end with ---")
            continue
        head, body = (text[4:end], text[end + 5 :]) if end >= 0 else (text[4:], "")
        try:
            fm = yaml.safe_load(head)
        except yaml.YAMLError as exc:
            bad("skill_frontmatter_yaml_malformed", md, str(exc).splitlines()[0])
            continue
        if not isinstance(fm, dict):
            bad("skill_frontmatter_wrong_type", md, "front matter must be a YAML mapping")
            continue
        name, desc = fm.get("name"), fm.get("description")
        if not isinstance(name, str) or not name.strip():
            bad("skill_name_missing", md, "name is required, a non-empty string")
        else:
            if name != child.name:
                bad("house", md, f"name {name!r} differs from the folder name {child.name!r}")
            if not _text_ok(name):
                bad("skill_name_character_unsupported", md, "name has unsupported characters")
            if len(f"{plugin_name}:{name}") > 64:
                bad("skill_identity_too_long", md, f"'{plugin_name}:{name}' is over 64 characters")
            if name in names:
                bad("skill_identity_duplicate", md, f"name {name!r} is also used by {names[name].parent.name}")
            names[name] = md
        if not isinstance(desc, str) or not desc.strip():
            bad("skill_description_missing", md, "description is required, a non-empty string")
        elif len(desc) > 1024:
            bad("skill_description_too_long", md, f"description is {len(desc)} characters; the limit is 1,024")
        elif not _text_ok(desc):
            bad("skill_description_character_unsupported", md, "description has unsupported characters")
        for key in set(fm) - {"name", "description"}:
            bad("house", md, f"front matter field '{key}'" + (" is read only by Claude Code" if key in CLAUDE_ONLY_FRONTMATTER else " is not used by Codex"))
        if not body.strip():
            bad("skill_body_empty", md, "the instructions are empty")
        n_valid += 1
        _skill_behaviour(child.name, md, text, bad)
        _agent_yaml(child, bad)
        for other in child.rglob("*"):
            if other.is_file() and other != md and not (other.parent == child / "agents" and other.name == "openai.yaml"):
                bad("house", other, "a skill folder holds SKILL.md and agents/openai.yaml only (no scripts, references or assets)")
    if n_valid == 0:
        bad("archive_plugin_files_missing", "skills", "at least one valid skill is required")


def _fenced_commands(text: str) -> list[str]:
    """Lines of the code blocks that are shell commands (```bash, ```sh, or no language). A ```json block is an example of a file, not a command."""
    commands, lang = [], None
    for line in text.split("\n"):
        m = MD_FENCE.match(line)
        if m:
            lang = None if lang is not None else line.strip()[3:].strip().lower()
            continue
        if lang is not None and lang in {"", "bash", "sh", "shell", "console", "zsh"} and line.strip():
            commands.append(line.strip())
    return commands


def _skill_behaviour(name: str, md: Path, text: str, bad) -> None:
    """What the skill may make the model do: detect the CLI, explain, and write only what the user agreed to. Nothing is installed or fetched."""
    commands = _fenced_commands(text)
    for command in commands:
        if not command.startswith("cassette "):
            bad("house", md, f"code block line {command[:60]!r} is not a cassette command: a skill runs nothing else")
        if BANNED_COMMAND.search(command):
            bad("house", md, f"code block line {command[:60]!r} installs, fetches or changes the machine")
    if commands[:1] != ["cassette --version"]:
        bad("house", md, "the first command must be `cassette --version`, the check that the program is installed")
    flat = " ".join(text.split())
    for phrase in (
        "prints anything else", "Only give them the link", "Do not try to install it yourself", "do not open or fetch the link yourself",
        "https://pypi.org/project/cassette-bio/",
    ):  # fmt: skip
        if phrase not in flat:
            bad("house", md, f"missing the stop instruction {phrase!r} (the version check must stop on anything but a cassette version line, and only link to PyPI)")
    needs = {
        "splice": "replaces an existing file without asking", "fair-benchmark": "replaces an existing file without asking",
        "curate-screen": "get the user's agreement before writing", "dub": "without asking",
    }  # fmt: skip
    if name in needs and needs[name] not in flat:
        bad("house", md, f"missing the rule to agree writes with the user first ({needs[name]!r}): the command would overwrite silently")
    if name == "dub" and "--force" not in flat:
        bad("house", md, "dub must say that --force is needed to replace an output")


def _agent_yaml(skill: Path, bad) -> None:
    path = skill / "agents" / "openai.yaml"
    if not path.is_file():
        return
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        bad("skill_agent_yaml_malformed", path, str(exc).splitlines()[0])
        return
    if not isinstance(doc, dict):
        bad("skill_agent_top_level_wrong_type", path, "must be a YAML mapping")
        return
    iface = doc.get("interface")
    if not isinstance(iface, dict):
        bad("skill_agent_interface_missing", path, "interface (a mapping) is required when the file is included")
        return
    for key in ("display_name", "short_description"):
        if not isinstance(iface.get(key), str) or not iface[key].strip():
            bad(f"skill_agent_{key}_missing", path, f"interface.{key} is required and must be a non-empty string")
    for key in ("icon_small", "icon_large"):
        if key in iface:
            bad("house", path, f"interface.{key}: skills carry no assets here")
    if "brand_color" in iface and not (isinstance(iface["brand_color"], str) and HEX_COLOR.match(iface["brand_color"])):
        bad("skill_agent_brand_color_format", path, "brand_color must be a six-digit hex colour")
    if "default_prompt" in iface and (not isinstance(iface["default_prompt"], str) or not iface["default_prompt"].strip()):
        bad("skill_agent_default_prompt_wrong_type", path, "default_prompt must be a non-empty string")
    for key in set(doc) - {"interface", "policy", "dependencies"}:
        bad("layout", path, f"top-level key '{key}' is not one the documentation lists")
    if "dependencies" in doc:
        bad("house", path, "dependencies (an MCP tool dependency): this edition has no server")
    policy = doc.get("policy")
    if policy is not None:
        if not isinstance(policy, dict) or set(policy) - {"products", "allow_implicit_invocation"}:
            bad("skill_agent_allow_implicit_invocation_wrong_type", path, "policy may contain only products and allow_implicit_invocation")
        else:
            if "allow_implicit_invocation" in policy and not isinstance(policy["allow_implicit_invocation"], bool):
                bad("skill_agent_allow_implicit_invocation_wrong_type", path, "allow_implicit_invocation must be true or false")
            prods = policy.get("products", [])
            if not isinstance(prods, list) or set(prods) - {"CHAT", "CODEX"}:
                bad("skill_agent_allow_implicit_invocation_wrong_type", path, "products must contain CHAT, CODEX or both")


def _image(f: Path, data: bytes, bad) -> None:
    suffix = f.suffix.lower()
    if len(data) > 5 * MIB:
        bad("image_file_too_large", f, "image over 5 MiB")
    info = image_size(data, suffix)
    if info is None:
        bad("raster_image_decode_failed" if suffix != ".svg" else "svg_xml_malformed", f, "not a readable image of its kind")
        return
    kind, w, h = info
    kinds = {"png": {".png"}, "jpeg": {".jpg", ".jpeg"}, "webp": {".webp"}, "svg": {".svg"}}
    if suffix not in kinds[kind]:
        bad("raster_image_extension_content_mismatch", f, f"the content is {kind} but the name ends in {suffix}")
    if w != h:
        bad("raster_image_not_square", f, f"{w} x {h}; icons and logos must be square")
    if w < 48 or h < 48:
        bad("raster_image_dimensions_too_small", f, f"{w} x {h}; at least 48 x 48")
    if kind != "svg" and (w > 4096 or h > 4096):
        bad("raster_image_dimensions_too_large", f, f"{w} x {h}; at most 4096 x 4096")
    if kind == "png":
        meta = [c for c in (claude._png_chunks(data) or []) if c in (b"tEXt", b"iTXt", b"zTXt", b"eXIf")]
        if meta:
            bad("house", f, f"PNG carries metadata chunks {[c.decode() for c in meta]}; export it without metadata")
    if b"PK\x03\x04" in data:
        bad("house", f, "the image looks like it holds a zip archive")
    if kind == "svg":
        text = data.decode("utf-8", "replace").lower()
        for needle in ("<script", "onload", "onclick", "javascript:", "<foreignobject", "<style", "href="):
            if needle in text:
                bad("house", f, f"SVG contains {needle}")


# --- the ZIP the portal takes -------------------------------------------------------------------------------------------------
def build_zip(folder: str | Path, out: str | Path) -> list[Finding]:
    """Write the folder as a ZIP (plugin files at the archive root, sorted, fixed timestamps), then check the ZIP's own entries."""
    root = Path(folder).resolve()
    out = Path(out)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in sorted(q for q in root.rglob("*") if q.is_file()):
            info = zipfile.ZipInfo(str(p.relative_to(root)).replace("\\", "/"), date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, p.read_bytes())
    findings: list[Finding] = []
    with zipfile.ZipFile(out) as zf:
        if zf.testzip() is not None:
            findings.append(Finding(f"archive_member_unreadable: {out.name}: a member fails its checksum"))
        members = [(i.filename, i.file_size) for i in zf.infolist() if not i.is_dir()]
        findings.extend(archive_findings(members, out.name))
        if "plugin.json" not in {m for m, _ in members}:
            findings.append(Finding(f"plugin_manifest_missing: {out.name}: plugin.json is not at the archive root"))
    if out.stat().st_size > MAX_ZIP:
        findings.append(Finding(f"archive_too_large: {out.name}: over 100 MB"))
    return findings


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    zip_out = None
    if "--zip" in args:
        i = args.index("--zip")
        try:
            zip_out = args[i + 1]
        except IndexError:
            print(__doc__)
            return 2
        del args[i : i + 2]
    if len(args) != 1:
        print(__doc__)
        return 2
    findings = check(args[0])
    if zip_out and not findings:
        findings.extend(build_zip(args[0], zip_out))
        if not findings:
            print(f"wrote {zip_out}")
    for f in findings:
        print(f)
    print(f"{len(findings)} finding(s)" if findings else "no findings")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())

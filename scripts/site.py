#!/usr/bin/env python3
"""Small command wrapper around Hugo; no external Python packages required."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
KINDS = {"journal", "preprint", "thesis", "talk", "poster", "project"}
STATUSES = {"published", "accepted", "submitted", "preprint", "ongoing", "presented", "completed"}


def hugo(root=ROOT):
    binary = root / ".tools/hugo"
    if not binary.is_file():
        raise ValueError("Run: python3 scripts/install_hugo.py")
    version = json.loads((root / "tools.lock.json").read_text())["hugo"]["version"]
    actual = subprocess.check_output([str(binary), "version"], text=True)
    if not re.match(r"hugo v" + re.escape(version) + r"[ -]", actual):
        raise ValueError("Hugo version mismatch; run scripts/install_hugo.py")
    return str(binary)


def validate_source(root=ROOT, release=False, base_url=None):
    profile = json.loads((root / "data/profile.json").read_text())
    if profile.get("fixture") or profile.get("placeholder"):
        raise ValueError("Test profile belongs only in tests/fixtures/data")
    for lang in ("en", "zh"):
        for field in ("name", "intro", "affiliation", "role", "research"):
            if not isinstance(profile.get(field, {}).get(lang), str):
                raise ValueError("profile.{}.{} must be a string".format(field, lang))
    if profile.get("cv") and profile.get("cvLanguage") not in {"en", "zh"}:
        raise ValueError("profile.cvLanguage must identify the real CV file language (en or zh)")
    navigation = json.loads((root / "data/navigation.json").read_text())
    nav_ids = set()
    for item in navigation:
        ident = item.get("page", "")
        if ident in nav_ids or not (ident == "/" or re.fullmatch(r"[a-z0-9]+(?:[-/][a-z0-9]+)*", ident)):
            raise ValueError("navigation.page must be a unique stable section path")
        nav_ids.add(ident)
        if any(not item.get("label", {}).get(lang) for lang in ("en", "zh")):
            raise ValueError("navigation requires en and zh labels")
    home = json.loads((root / "data/home.json").read_text())
    block_ids = set()
    for block in home["blocks"]:
        ident = block.get("id", "")
        if ident in block_ids or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", ident):
            raise ValueError("home block IDs must be unique and stable")
        block_ids.add(ident)
        if any(not block.get("title", {}).get(lang) for lang in ("en", "zh")):
            raise ValueError("home block requires en and zh titles")
        for key in ("items", "publications"):
            if not isinstance(block.get(key), list) or len(set(block[key])) != len(block[key]):
                raise ValueError("home block " + key + " must be a unique ID array")
    entries = json.loads((root / "data/publications.json").read_text())
    if not isinstance(entries, list):
        raise ValueError("publications.json must contain an array")
    ids = set()
    for entry in entries:
        ident = entry.get("id", "")
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", ident) or ident in ids:
            raise ValueError("Publication ID must be unique and stable: " + ident)
        ids.add(ident)
        if not isinstance(entry.get("publish"), bool):
            raise ValueError(ident + ": publish must be true or false")
        if not entry["publish"]:
            continue
        for field in ("title", "authors", "year", "kind", "status"):
            if not entry.get(field):
                raise ValueError(ident + ": missing " + field)
        if not isinstance(entry["authors"], list) or any(not isinstance(a, str) or not a.strip() for a in entry["authors"]):
            raise ValueError(ident + ": authors must be a nonempty ordered list")
        if not isinstance(entry["year"], int) or not 1000 <= entry["year"] <= 9999:
            raise ValueError(ident + ": invalid year")
        if entry["kind"] not in KINDS or entry["status"] not in STATUSES:
            raise ValueError(ident + ": unknown kind/status")
        if entry.get("fixture") or entry.get("placeholder"):
            raise ValueError(ident + ": test entries cannot be published")
        for key, url in entry.get("links", {}).items():
            if key not in {"doi", "arxiv", "url", "pdf", "code", "bibtex"}:
                raise ValueError(ident + ": unknown link label " + key)
            if not isinstance(url, str) or not url.strip():
                raise ValueError(ident + ": remove empty links instead of leaving blank buttons")
            if urlsplit(url).scheme and urlsplit(url).scheme not in {"https", "http"}:
                raise ValueError(ident + ": unsupported URL")
    # The supplied authoring format is YAML front matter; Hugo parses all YAML.
    # These focused checks enforce explicit, stable identifiers before rendering.
    for lang in ("en", "zh"):
        keys = set()
        for path in (root / "content" / lang).rglob("*.md"):
            source = path.read_text(encoding="utf-8")
            if not source.startswith("---\n") or "\n---" not in source[4:]:
                raise ValueError(str(path) + ": use the provided YAML front-matter template")
            front = source.split("---", 2)[1]
            match = re.search(r"(?m)^translationKey:\s*([^\n#]+)", front)
            key = match.group(1).strip().strip("\"'") if match else ""
            if not key or key in keys:
                raise ValueError(str(path) + ": translationKey must be explicit and unique per language")
            keys.add(key)
            if path.name == "_index.md":
                continue
            slug = re.search(r"(?m)^slug:\s*[\"']?([a-z0-9]+(?:-[a-z0-9]+)*)[\"']?\s*$", front)
            if not slug:
                raise ValueError(str(path) + ": set an explicit lowercase stable slug")
            if "teaching" in path.parts and not re.search(r"(?m)^courseYear:\s*[12][0-9]{3}\s*$", front):
                raise ValueError(str(path) + ": teaching needs the actual courseYear")
            if path.parent.name == "writing" or "writing" in path.parts:
                if not re.search(r"(?m)^format:\s*[\"']?(full|introduction|external)[\"']?\s*$", front):
                    raise ValueError(str(path) + ": writing format must be full/introduction/external")
    if release:
        parsed = urlsplit(base_url or "")
        if parsed.scheme != "https" or not parsed.hostname or parsed.hostname.endswith((".invalid", ".test", ".example")) or parsed.hostname in {"localhost", "example.org", "example.com", "example.net"}:
            raise ValueError("Release requires the confirmed public HTTPS --base-url")
        if profile.get("publish_ready") is not True:
            raise ValueError("Publication is disabled: confirm content and destination, then set profile.publish_ready = true")
        for lang in ("en", "zh"):
            if any(not profile[field][lang].strip() for field in ("name", "role")):
                raise ValueError("Release needs confirmed name and academic role for " + lang)
        if not any(profile["research"][lang].strip() for lang in ("en", "zh")):
            raise ValueError("Release needs a confirmed research summary in at least one language")
    return profile


def build(root=ROOT, base_url=None, preview=False, destination=None, release=False, quiet=False):
    validate_source(root, release=release, base_url=base_url)
    binary = hugo(root)
    environment = "development" if preview else "production"
    if not base_url:
        effective_config = json.loads(subprocess.check_output(
            [binary, "config", "--environment", environment, "--format", "json"],
            cwd=root, text=True))
        base_url = effective_config["baseurl"]
    cache = root / ".cache"
    cache.mkdir(exist_ok=True)
    output = destination or root / ("preview-public" if preview else "public")
    output = Path(output).resolve()
    # Every caller is internal or chooses the two documented output directories.
    if output == root or not (output == root / "public" or output == root / "preview-public" or cache in output.parents):
        raise ValueError("Refusing to replace an arbitrary output directory")
    with tempfile.TemporaryDirectory(prefix="build-", dir=cache) as tmp:
        staging = Path(tmp) / "site"
        command = [binary, "--environment", environment,
                   "--destination", str(staging), "--cacheDir", str(cache / "hugo"),
                   "--panicOnWarning", "--printI18nWarnings", "--printPathWarnings"]
        if base_url:
            command.extend(["--baseURL", base_url.rstrip("/") + "/"])
        if preview:
            command.append("--buildDrafts")
        if quiet:
            command.append("--quiet")
        subprocess.run(command, cwd=root, check=True)
        # GitHub Pages needs /404.html; Hugo puts multilingual 404s under /en and /zh.
        shutil.copyfile(staging / "en/404.html", staging / "404.html")
        from verify import verify_output
        verify_output(staging, base_url, preview=preview)
        if output.exists():
            shutil.rmtree(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(staging), output)
    if not quiet:
        print("Local {} build: {}".format("preview" if preview else "production-mode", output))
    return output


def preview_server(port, fixtures=False):
    validate_source()
    (ROOT / ".cache").mkdir(exist_ok=True)
    # A fresh destination prevents stale samples/PDFs surviving a mode switch.
    with tempfile.TemporaryDirectory(prefix="preview-", dir=ROOT / ".cache") as destination:
        command = [hugo(), "server", "--environment", "development" if fixtures else "authoring", "--buildDrafts",
                   "--bind", "127.0.0.1", "--port", str(port),
                   "--baseURL", "http://127.0.0.1:{}/".format(port),
                   "--cacheDir", str(ROOT / ".cache/hugo"), "--destination", destination,
                   "--disableLiveReload", "--noHTTPCache", "--disableFastRender",
                   "--printI18nWarnings"]
        subprocess.run(command, cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    preview = commands.add_parser("preview", help="Local loopback author preview, including drafts; fixtures are opt-in")
    preview.add_argument("--port", type=int, default=1313)
    preview.add_argument("--fixtures", action="store_true", help="Include clearly labeled technical fixtures for layout testing")
    for name in ("build", "release"):
        sub = commands.add_parser(name, help="Build locally; release adds publication readiness checks")
        sub.add_argument("--base-url", required=name == "release")
    commands.add_parser("check", help="Run isolated acceptance checks; never publishes")
    args = parser.parse_args()
    try:
        if args.command == "preview":
            preview_server(args.port, args.fixtures)
        elif args.command == "check":
            from verify import acceptance_checks
            acceptance_checks(ROOT)
        else:
            build(base_url=args.base_url, release=args.command == "release")
    except (ValueError, AssertionError, subprocess.CalledProcessError) as error:
        print("ERROR: " + str(error), file=sys.stderr)
        raise SystemExit(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

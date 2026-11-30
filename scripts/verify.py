"""Static-output checks and isolated authoring/rollback exercises. Python stdlib only."""
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import unquote, urljoin, urlsplit
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
import platform


class Document(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.refs, self.ids, self.canonical, self.alternates = [], set(), [], []
        self.lang, self.h1, self.scripts, self.errors = "", 0, 0, []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "html":
            self.lang = attr.get("lang", "")
        if tag == "h1":
            self.h1 += 1
        if tag == "script":
            self.scripts += 1
        if "id" in attr:
            if attr["id"] in self.ids:
                self.errors.append("duplicate id: " + attr["id"])
            self.ids.add(attr["id"])
        if tag == "img" and not attr.get("alt", "").strip():
            self.errors.append("image without alt text")
        for key in ("href", "src"):
            if key in attr:
                if not attr[key].strip() or attr[key] == "#":
                    self.errors.append("empty link")
                self.refs.append(attr[key])
        if tag == "link" and attr.get("rel") == "canonical":
            self.canonical.append(attr.get("href"))
        if tag == "link" and "hreflang" in attr:
            self.alternates.append((attr["hreflang"], attr.get("href", "")))
        if tag == "meta" and attr.get("http-equiv", "").lower() == "refresh":
            self.refs.append(attr.get("content", "").split("url=", 1)[-1])


def verify_output(output, base_url, preview=False):
    output = Path(output)
    base_url = base_url.rstrip("/") + "/"
    base = urlsplit(base_url)
    docs = {}
    errors = []
    for path in output.rglob("*.html"):
        relative = path.relative_to(output).as_posix()
        if preview and relative.startswith("fixtures/"):
            continue
        text = path.read_text()
        doc = Document(text)
        docs[relative] = doc
        errors += [relative + ": " + item for item in doc.errors]
        if doc.h1 != 1:
            errors.append(relative + ": expected one h1")
        if not doc.lang:
            errors.append(relative + ": missing HTML language")
        if relative.startswith("zh/") and not "http-equiv=\"refresh\"" in text and doc.lang != "zh-Hant":
            errors.append(relative + ": incorrect Chinese language")
        if doc.scripts:
            errors.append(relative + ": unexpected JavaScript")
        if "404.html" not in relative and len(doc.canonical) != 1:
            errors.append(relative + ": canonical missing or duplicated")
        if not preview:
            for marker in ("LOCAL FIXTURE", "本機測試樣本", "REPLACE", "Lorem ipsum", 'data-fixture="true"', 'class="preview-banner"', 'class="preview-panel"'):
                if marker in text:
                    errors.append(relative + ": production contains " + marker)

    def local_path(url, source):
        origin = urljoin(base_url, source)
        parsed = urlsplit(urljoin(origin, url))
        if parsed.scheme not in {"http", "https"} or parsed.netloc != base.netloc:
            return None, ""
        if not parsed.path.startswith(base.path):
            errors.append(source + ": escaped project base path: " + url)
            return None, ""
        relative = unquote(parsed.path[len(base.path):])
        candidate = output / relative
        if parsed.path.endswith("/") or candidate.is_dir():
            candidate = candidate / "index.html"
        if not candidate.is_file():
            errors.append(source + ": broken internal URL " + url)
        return candidate, unquote(parsed.fragment)

    links = 0
    for relative, doc in docs.items():
        for link in doc.refs:
            links += 1
            target, anchor = local_path(link, relative)
            if target and anchor and target.suffix == ".html":
                target_doc = docs.get(target.relative_to(output).as_posix())
                if target_doc and anchor not in target_doc.ids:
                    errors.append(relative + ": missing anchor in " + link)
        for lang, link in doc.alternates:
            target, _ = local_path(link, relative)
            if target and target.is_file():
                target_doc = docs.get(target.relative_to(output).as_posix())
                if target_doc and lang != "x-default" and target_doc.lang != lang:
                    errors.append(relative + ": hreflang disagrees with destination")
    for path in output.rglob("*.xml"):
        relative = path.relative_to(output).as_posix()
        tree = ET.parse(path)
        for element in tree.iter():
            name = element.tag.rsplit("}", 1)[-1]
            if name in {"loc", "link", "guid"} and element.text and element.text.strip():
                local_path(element.text.strip(), relative)
        if not preview:
            text = path.read_text()
            if any(token in text for token in ("specimen", "LOCAL FIXTURE", "本機測試樣本", "REPLACE")):
                errors.append(relative + ": fixture in feed/sitemap")
    for path in output.rglob("*.css"):
        for link in re.findall(r"url\(['\"]?([^)'\"]+)", path.read_text()):
            local_path(link, path.relative_to(output).as_posix())
    if not preview:
        for directory in ("docs", "tests", "fixtures", "scripts", "config", ".git", ".github", "website-home-update"):
            if (output / directory).exists():
                errors.append("Internal directory was published: " + directory)
        for name in ("README.md", "AGENTS.md", "PROJECT_BRIEF.md", "REVISION_SPEC.md", "AGENTS_ADDENDUM.md", "ACCEPTANCE.md"):
            if (output / name).exists():
                errors.append("Internal document was published: " + name)
    if errors:
        raise ValueError("\n".join(errors[:40]))
    return {"html_pages": len(docs), "checked_links": links, "xml_files": len(list(output.rglob("*.xml")))}


def acceptance_checks(root):
    import importlib.util
    spec = importlib.util.spec_from_file_location("website_commands", root / "scripts/site.py")
    commands = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(commands)
    build, hugo, validate_source = commands.build, commands.hugo, commands.validate_source
    checks = []
    metrics = []

    def passed(name):
        checks.append(name)
        print("PASS " + name)

    cache = root / ".cache"
    cache.mkdir(exist_ok=True)
    for base, name in (("https://example.invalid/", "root"), ("https://example.invalid/project-test/", "subpath")):
        for preview in (False, True):
            label = ("preview-" if preview else "production-") + name
            out = build(root, base, preview, cache / "verification" / label, quiet=True)
            metrics.append(dict(name=label, **verify_output(out, base, preview)))
            assert (out / "404.html").exists()
            assert all((out / lang / section / "index.html").exists() for lang in ("en", "zh") for section in ("", "academic", "research", "teaching", "writing", "notes", "about"))
            passed(label + ": links, assets, metadata, XML, main pages, and 404")
            if preview:
                en = (out / "en/notes/translation-specimen/index.html").read_text()
                zh = (out / "zh/notes/translation-specimen/index.html").read_text()
                assert '/zh/notes/translation-specimen/"' in en and '/en/notes/translation-specimen/"' in zh
                math = (out / "en/notes/math-specimen/index.html").read_text()
                reading = (out / "zh/writing/reading-specimen/index.html").read_text()
                assert "only in English" in math and "目前僅有繁體中文" in reading
                assert 'hreflang="zh-Hant"' not in math and 'hreflang="en"' not in reading
                assert 'href="' + urlsplit(base).path + 'zh/notes/"' in math
                assert "math-specimen/" in (out / "zh/notes/index.html").read_text()
                assert "reading-specimen/" in (out / "en/writing/index.html").read_text()
                assert math.count("<math ") == 8 and "<mtable" in math and "<msubsup>" in math
                assert 'class="math-block"' in math and 'class="table-scroll"' in math
                assert 'class="footnotes"' in math and 'class="footnotes"' in reading
                assert '<h3 class="year-heading">2024</h3>' in (out / "en/teaching/index.html").read_text()
                for lang in ("en", "zh"):
                    research = (out / lang / "research/index.html").read_text()
                    for kind in commands.KINDS:
                        assert 'id="fixture-' + kind + '"' in research
                    assert research.index("Test Author A") < research.index("Test Author B")
                    assert "doi.org" not in research and "arxiv.org" not in research
                    assert (out / lang / "notes/old-translation-specimen/index.html").exists()
                passed(label + ": translation pairing, original-language indexes, math, citations, and aliases")

    # Work only in a disposable copy. None of these test edits touch author content.
    with tempfile.TemporaryDirectory(prefix="authoring-", dir=cache) as temp:
        work = Path(temp)
        for directory in ("config", "content", "data", "layouts", "assets", "i18n", "archetypes", "static", "scripts", "tests", ".github"):
            shutil.copytree(root / directory, work / directory, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(root / "tools.lock.json", work / "tools.lock.json")
        (work / ".tools").mkdir()
        shutil.copyfile(root / ".tools/hugo", work / ".tools/hugo")
        (work / ".tools/hugo").chmod(0o755)
        binary = hugo(work)
        # A normal build must check absolute links against the production URL.
        production_config = work / "config/production/hugo.toml"
        original_config = production_config.read_text()
        production_config.write_text("baseURL = 'https://config-check.invalid/'\n" +
                                     re.sub(r"(?m)^baseURL\s*=.*\n?", "", original_config))
        out = build(work, quiet=True)
        assert Document((out / "index.html").read_text()).canonical == ["https://config-check.invalid/"]
        about = work / "content/en/about/_index.md"
        original_about = about.read_text()
        about.write_text(original_about + "\n[Broken internal link](https://config-check.invalid/missing-build-check/)\n")
        try:
            build(work, quiet=True)
        except ValueError as error:
            assert "broken internal URL https://config-check.invalid/missing-build-check/" in str(error)
        else:
            raise AssertionError("default build ignored a broken production-origin link")
        about.write_text(original_about)
        production_config.write_text(original_config)
        passed("default build uses production base URL and rejects broken absolute internal links")
        # Exact guide commands, executed in the disposable project.
        for kind, path in (("notes", "en/notes/workflow-note.md"), ("writing", "zh/writing/workflow-writing.md"), ("translation", "zh/notes/workflow-note.md"), ("research", "en/research/workflow-research.md"), ("teaching", "en/teaching/workflow-course.md")):
            subprocess.run([binary, "new", "content", "--kind", kind, "content/" + path, "--cacheDir", str(work / ".cache/hugo")], cwd=work, check=True, capture_output=True)
        for path in (work / "content").rglob("workflow-*.md"):
            source = path.read_text().replace('"REPLACE — 請填入原文標題"', '"Authoring rehearsal"').replace("placeholder: true", "placeholder: false").replace("draft: true", "draft: false")
            source = re.sub(r"(?m)^(date|lastmod):.*", r"\1: 2026-01-01T09:00:00+08:00", source)
            path.write_text(source + "\nThis isolated rehearsal is never part of the real site.\n")
        # The translation template must share the original's explicit key.
        translated = work / "content/zh/notes/workflow-note.md"
        assert "translationKey: \"workflow-note\"" in translated.read_text()
        translated.write_text(translated.read_text().replace('featured: false', 'featured: false\naliases: ["/zh/notes/old-name/"]'))
        note = work / "content/en/notes/workflow-note.md"
        note.write_text(note.read_text().replace("featured: false", "featured: true"))
        bundle = work / "content/en/notes/bundle-rehearsal"
        bundle.mkdir()
        (bundle / "index.md").write_text('---\ntitle: Asset rehearsal\nslug: bundle-rehearsal\ntranslationKey: bundle-rehearsal\ndate: 2026-01-01\ndraft: false\n---\n\n![A square diagram](diagram.svg)\n\n[Research]({{< relref "/research" >}})\n')
        shutil.copyfile(root / "tests/fixtures/static/fixtures/diagram.svg", bundle / "diagram.svg")
        profile = json.loads((work / "data/profile.json").read_text())
        profile["cv"] = "files/cv.pdf"
        profile["cvLanguage"] = "en"
        (work / "static/files").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / "tests/fixtures/static/fixtures/sample-cv.pdf", work / "static/files/cv.pdf")
        (work / "data/profile.json").write_text(json.dumps(profile))
        entry = {"id":"workflow-paper", "publish":True, "title":"Authoring rehearsal", "authors":["Rehearsal A", "Rehearsal B"], "year":2026, "kind":"preprint", "status":"preprint", "links":{}}
        original_publications = json.loads((work / "data/publications.json").read_text())
        (work / "data/publications.json").write_text(json.dumps(original_publications + [entry]))
        out = build(work, "https://example.invalid/rehearsal/", quiet=True)
        assert (out / "en/notes/workflow-note/index.html").exists()
        assert (out / "zh/writing/workflow-writing/index.html").exists()
        assert (out / "zh/notes/old-name/index.html").exists()
        assert (out / "en/notes/bundle-rehearsal/diagram.svg").exists()
        assert 'href="/rehearsal/en/research/"' in (out / "en/notes/bundle-rehearsal/index.html").read_text()
        for lang in ("en", "zh"):
            assert "workflow-paper" in (out / lang / "research/index.html").read_text()
            assert "/rehearsal/files/cv.pdf" in (out / lang / "about/index.html").read_text()
        assert "workflow-note/" in (out / "index.html").read_text()
        passed("authoring: five archetypes, bilingual publication source, translation, featured item, CV, leaf bundle, relref, and alias")
        note.write_text(note.read_text().replace("Authoring rehearsal", "Renamed title"))
        pdf = work / "static/files/cv.pdf"
        pdf.write_bytes(pdf.read_bytes().replace(b"NOT A REAL CV", b"REVISED TEST "))
        out = build(work, "https://example.invalid/rehearsal/", quiet=True)
        assert "Renamed title" in (out / "en/notes/workflow-note/index.html").read_text()
        assert b"REVISED TEST" in (out / "files/cv.pdf").read_bytes()
        passed("stable URL after title change and CV file replacement")
        note.unlink()
        build(work, "https://example.invalid/rehearsal/", quiet=True)
        assert not (out / "en/notes/workflow-note/index.html").exists()
        passed("clean production rebuild removes deleted pages")
        # Invalid math must fail a build rather than quietly publishing raw LaTeX.
        translated.write_text(translated.read_text() + "\n\\(\\invalidWebsiteMacro{x}\\)\n")
        result = subprocess.run([binary, "--environment", "production", "--destination", str(work / ".cache/bad-math"), "--cacheDir", str(work / ".cache/hugo")], cwd=work, capture_output=True, text=True)
        assert result.returncode != 0 and "invalidWebsiteMacro" in result.stdout + result.stderr, result.stdout + result.stderr
        passed("unknown math commands block the build")
        translated.write_text(translated.read_text().replace("\\(\\invalidWebsiteMacro{x}\\)", ""))
        translated.write_text(translated.read_text().replace("placeholder: false", "placeholder: true"))
        result = subprocess.run([binary, "--environment", "production", "--destination", str(work / ".cache/bad-placeholder"), "--cacheDir", str(work / ".cache/hugo")], cwd=work, capture_output=True, text=True)
        assert result.returncode != 0 and "placeholder" in result.stdout + result.stderr, result.stdout + result.stderr
        passed("published placeholders are rejected")

        # Safe, traceable Git rollback, with an explicitly test-only local identity.
        history = work / "git-rehearsal"
        history.mkdir()
        def git(*args):
            return subprocess.run(["git", "-c", "user.name=Website Test Fixture", "-c", "user.email=fixture@example.invalid", *args], cwd=history, text=True, capture_output=True, check=True)
        git("init", "--initial-branch=main")
        sample = history / "note.md"
        sample.write_text("before\n")
        git("add", "note.md"); git("commit", "-m", "Test baseline")
        sample.write_text("uncommitted test\n")
        git("restore", "--", "note.md")
        assert sample.read_text() == "before\n"
        sample.write_text("after\n")
        git("add", "note.md"); git("commit", "-m", "Test update")
        git("revert", "--no-edit", "HEAD")
        assert sample.read_text() == "before\n"
        bundle = work / "rehearsal.bundle"
        git("bundle", "create", str(bundle), "--all")
        git("bundle", "verify", str(bundle))
        subprocess.run(["git", "clone", str(bundle), str(work / "restored")], check=True, capture_output=True)
        assert (work / "restored/note.md").read_text() == "before\n"
        passed("isolated git restore/revert, bundle backup, verification, and restore")

    try:
        validate_source(root, release=True, base_url="https://example.invalid/")
    except ValueError:
        passed("release rejects an unconfigured public URL")
    else:
        raise AssertionError("unconfigured release was permitted")
    if not json.loads((root / "data/profile.json").read_text())["publish_ready"]:
        try:
            validate_source(root, release=True, base_url="https://website-validation.invalid-host.org/")
        except ValueError as error:
            assert "Publication is disabled" in str(error)
            passed("release is disabled until profile and destination are confirmed")
        else:
            raise AssertionError("readiness gate failed")
    workflow = (root / ".github/workflows/pages.yml").read_text()
    lock = json.loads((root / "tools.lock.json").read_text())
    for action, version in lock["actions"].items():
        assert action + "@" + version["commit"] in workflow
    assert workflow.count("pages: write") == 1 and workflow.count("id-token: write") == 1
    assert "github.event_name != 'pull_request'" in workflow and "vars.PUBLISH_SITE == 'true'" in workflow
    assert "path: public" in workflow
    passed("workflow static checks: fixed commits, PR isolation, deployment gate, and output scope")
    from revision_checks import run_revision_checks
    checks.extend(run_revision_checks(root, commands))
    report = {"executed_at": datetime.now(timezone(timedelta(hours=8))).isoformat(), "environment": {"system": platform.system(), "architecture": platform.machine(), "python": platform.python_version(), "hugo": lock["hugo"]["version"]}, "checks": checks, "metrics": metrics, "remote_actions": "NOT RUN", "public_site": "NOT RUN", "browser": "NOT RUN by this command; manual review records are kept outside the website repository"}
    (cache / "verification-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print("{} acceptance groups passed. Report: .cache/verification-report.json".format(len(checks)))

"""Revision 2 exercises, using the existing isolated Hugo build/check workflow."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit


def run_revision_checks(root, commands):
    import re
    from html import unescape
    checks, changes = [], {}
    def passed(name):
        checks.append(name)
        print('PASS revision: ' + name)
    def snapshot(work):
        result = {}
        for folder in ('content', 'data', 'layouts', 'assets', 'i18n', 'archetypes', 'config', 'static'):
            for file in (work / folder).rglob('*'):
                if file.is_file():
                    result[file.relative_to(work).as_posix()] = hashlib.sha256(file.read_bytes()).hexdigest()
        return result
    def write_json(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    def write_page(path, front, body=''):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('---\n' + front.strip() + '\n---\n' + body + '\n')

    for name in ('root', 'subpath'):
        out = root / '.cache/verification' / ('production-' + name)
        prefix = '/' if name == 'root' else '/project-test/'
        common = (out / 'index.html').read_text()
        assert 'http-equiv="refresh"' not in common and '<script' not in common
        assert 'lang="zh-Hant"' in common and 'lang="en"' in common
        assert 'href="https://example.invalid' + prefix + '"' in common
        assert 'hreflang="x-default"' in common
        for lang in ('en', 'zh'):
            html = (out / lang / 'index.html').read_text()
            assert 'http-equiv="refresh"' in html
            assert 'url=https://example.invalid' + prefix + '"' in html
            assert 'class="identity"' not in html
            assert 'href="' + prefix + lang + '/writing/"' in common
            assert 'href="' + prefix + lang + '/"' not in common
            import xml.etree.ElementTree as ET
            locations = [e.text for e in ET.parse(out / lang / 'sitemap.xml').iter() if e.tag.endswith('}loc')]
            assert 'https://example.invalid' + prefix + lang + '/' not in locations
            assert not (out / lang / 'index.xml').exists()
            inner = (out / lang / 'research/index.html').read_text()
            assert 'href="' + prefix + '"' in inner
            assert 'href="' + prefix + lang + '/"' not in inner
        assert 'waiting' not in common.lower() and '等待你的內容' not in common
        assert 'sample-cv.pdf' not in common
        assert not (out / 'en/topics').exists() and not (out / 'zh/topics').exists()
        assert not list(out.rglob('index.xml'))
        assert 'RSS' not in common and 'application/rss+xml' not in common
        fixture_hashes = {hashlib.sha256(x.read_bytes()).hexdigest() for x in (root / 'tests/fixtures/static').rglob('*') if x.is_file()}
        for file in out.rglob('*'):
            if file.is_file():
                assert hashlib.sha256(file.read_bytes()).hexdigest() not in fixture_hashes
                assert not any(x in file.relative_to(out).parts for x in ('tests', 'docs', 'fixtures', 'website-home-update'))
                if file.suffix in ('.html', '.xml', '.json', '.txt', '.svg', '.css'):
                    assert not any(token in file.read_text() for token in ('fixture-project', 'Name pending', '姓名待確認', 'LOCAL FIXTURE', '本機測試樣本'))
        baseline = root / '.cache/revision-2-before/urls.json'
        if baseline.exists():
            for url in json.loads(baseline.read_text()):
                target = out / url.lstrip('/')
                assert (target / 'index.html').exists() if url.endswith('/') else target.exists()
        passed(name + ': single bilingual home, language-home redirects, sitemap, RSS disabled, production isolation')

        # Academic consolidates existing sources; Notes stays visible without sample entries.
        home_nav = re.search(r'<nav class="main-nav"[^>]*>(.*?)</nav>', common, re.S).group(1)
        for lang in ('en', 'zh'):
            academic = (out / lang / 'academic/index.html').read_text()
            nav = re.search(r'<nav class="main-nav"[^>]*>(.*?)</nav>', academic, re.S).group(1)
            for section in ('academic', 'notes'):
                link = 'href="' + prefix + lang + '/' + section + '/"'
                assert link in home_nav and link in nav
            for section in ('research', 'teaching'):
                assert 'href="' + prefix + lang + '/' + section + '/"' not in home_nav + nav
                assert 'id="' + section + '"' in academic
                previous = (out / lang / section / 'index.html').read_text()
                intro = re.search(r'<div class="prose" lang="[^"]+">(.*?)</div>', previous, re.S)
                if intro:
                    assert intro.group(1) in academic
                for href in re.findall(r'<h3><a[^>]+href="([^"]+)"', previous):
                    assert academic.count('href="' + href + '"') == 1
                    detail = (out / urlsplit(href).path.removeprefix(prefix) / 'index.html').read_text()
                    assert '/academic/#' + section in detail
            assert 'id="publications"' in academic
            other = 'zh' if lang == 'en' else 'en'
            assert 'href="' + prefix + other + '/academic/"' in academic
            notes = (out / lang / 'notes/index.html').read_text()
            assert 'specimen' not in notes
            assert 'href="' + prefix + 'en/notes/mechanics-recitation-lecture-notes/"' in notes
            about = (out / lang / 'about/index.html').read_text()
            heading = 'Teaching Assistant Experience' if lang == 'en' else '教學助理經歷'
            assert heading in academic and heading in about
            teaching = (out / lang / 'teaching/index.html').read_text()
            intro = re.search(r'<div class="prose" lang="[^"]+">(.*?)</div>', teaching, re.S)
            assert intro and all(page.count(intro.group(1)) == 1 for page in (academic, about))
            assert 'EMI' in intro.group(1) and '<table' not in intro.group(1)
            courses = re.findall(r'<h3><a[^>]+href="([^"]+)"', teaching)
            assert all(about.count('href="' + href + '"') == 1 for href in courses)
            if lang == 'en':
                assert '>Research Experience</h2>' in about
        lecture_notes = (out / 'en/notes/mechanics-recitation-lecture-notes/index.html').read_text()
        mechanics = (out / 'en/teaching/mechanics-i-2026-fall/index.html').read_text()
        pdf_links = re.findall(r'href="([^"]+\.pdf)"', lecture_notes)
        assert pdf_links and pdf_links == re.findall(r'href="([^"]+\.pdf)"', mechanics)
        lecture_files = {prefix + 'files/teaching/mechanics-i-2026-fall/' + p.name
                         for p in (root / 'static/files/teaching/mechanics-i-2026-fall').glob('*.pdf')}
        assert set(pdf_links) == lecture_files, ('Update content/en/notes/mechanics-recitation-lecture-notes.md; '
                                                'missing PDFs: ' + str(sorted(lecture_files - set(pdf_links))))
        profile = json.loads((root / 'data/profile.json').read_text())
        if profile['research']['en']:
            interests = re.search(r'<ul class="research-interests">(.*?)</ul>', common, re.S).group(1)
            assert [unescape(item) for item in re.findall(r'<li>(.*?)</li>', interests)] == [item.strip() for item in profile['research']['en'].split(';') if item.strip()]
        passed(name + ': Academic combines research and teaching, keeps article routes, exposes Notes, and lists home research interests')

    with tempfile.TemporaryDirectory(prefix='revision-authoring-', dir=root / '.cache') as temp:
        work = Path(temp)
        for folder in ('content', 'data', 'layouts', 'assets', 'i18n', 'archetypes', 'config', 'static', 'scripts', 'tests', '.github'):
            shutil.copytree(root / folder, work / folder, ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copyfile(root / 'tools.lock.json', work / 'tools.lock.json')
        # Topic capability is exercised only in this disposable copy, never the public site.
        (work / 'config/production/hugo.toml').write_text("disableKinds = ['rss']\n")
        (work / '.tools').mkdir()
        shutil.copy2(root / '.tools/hugo', work / '.tools/hugo')
        binary = commands.hugo(work)
        original = snapshot(work)
        def stage(name, before):
            after = snapshot(work)
            changes[name] = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
            assert not any(k.startswith(('layouts/', 'assets/')) for k in changes[name]), changes[name]
            return after
        def build():
            return commands.build(work, 'https://example.invalid/revision-test/', quiet=True)
        def read(route):
            return (work / 'public' / route / 'index.html').read_text()

        # A single edit must update both the note/course PDF list and all course summaries.
        note_source = work / 'content/en/notes/mechanics-recitation-lecture-notes.md'
        course_source = work / 'content/en/teaching/mechanics-i-2026-fall.md'
        note_before, course_before = note_source.read_text(), course_source.read_text()
        note_source.write_text(re.sub(r'- \[([^\]]+)\]', '- [Isolated lecture title rehearsal]', note_before, count=1))
        course_source.write_text(re.sub(r'description: "[^"]*"', 'description: "Isolated course description rehearsal."', course_before, count=1))
        build()
        assert 'Isolated lecture title rehearsal' in read('en/notes/mechanics-recitation-lecture-notes')
        assert 'Isolated lecture title rehearsal' in read('en/teaching/mechanics-i-2026-fall')
        for lang in ('en', 'zh'):
            for section in ('about', 'academic'):
                assert 'Isolated course description rehearsal.' in read(lang + '/' + section)
        note_source.write_text(note_before)
        course_source.write_text(course_before)
        passed('one Notes edit updates both PDF lists; one course edit updates both About and Academic languages')

        # Optional modules use the same rules as any future generic section.
        original_nav = json.loads((work / 'data/navigation.json').read_text())
        assert all(item.get('whenContent') for item in original_nav if item['page'] == 'projects')
        assert any(item['page'] == 'notes' and not item.get('whenContent') for item in original_nav)
        for lang in ('en', 'zh'):
            write_page(work / 'content' / lang / 'optional-module-test/_index.md', 'title: Optional module rehearsal\ntranslationKey: optional-module-test')
        write_json(work / 'data/navigation.json', original_nav + [{'page':'optional-module-test', 'label':{'en':'Optional module','zh':'Optional module'}, 'whenContent':True}])
        build()
        assert '/en/optional-module-test/' not in read('')
        write_page(work / 'content/en/optional-module-test/item.md', 'title: Isolated navigation rehearsal\nslug: item\ntranslationKey: optional-module-item\ndraft: true', 'An isolated draft.')
        build()
        assert '/en/optional-module-test/' not in read('')
        note_nav = work / 'content/en/optional-module-test/item.md'
        note_nav.write_text(note_nav.read_text().replace('draft: true', 'draft: false'))
        build()
        assert '/en/optional-module-test/' in read('') and '/zh/optional-module-test/' in read('')
        for lang in ('en', 'zh'):
            shutil.rmtree(work / 'content' / lang / 'optional-module-test')
        write_json(work / 'data/navigation.json', original_nav)
        passed('optional generic modules hidden when empty or draft; published content reveals both entrances; Projects stays optional and Notes stays visible')
        for lang, title in (('en', 'Projects'), ('zh', '專案')):
            write_page(work / 'content' / lang / 'projects/_index.md', f'title: {title}\ntranslationKey: projects')
        project = work / 'content/zh/projects/fixture-project.md'
        subprocess.run([binary, 'new', 'content', '--kind', 'project', 'content/zh/projects/fixture-project.md', '--cacheDir', str(work / '.cache/hugo')], cwd=work, check=True, capture_output=True)
        source = project.read_text().replace('REPLACE — 請填入原文標題', '隔離演練專案').replace('description: ""', 'description: 隔離演練的簡介與連結，並非真實成果。').replace('draft: true', 'draft: false').replace('placeholder: true', 'placeholder: false').replace('links: []', 'links:\n  - label: Hugo documentation\n    url: https://gohugo.io/documentation/\n  - label: GitHub Pages documentation\n    url: https://docs.github.com/en/pages')
        project.write_text(source)
        build()
        detail = read('zh/projects/fixture-project')
        assert 'Hugo documentation' in detail and 'GitHub Pages documentation' in detail
        assert 'https://gohugo.io/documentation/' in detail and 'https://docs.github.com/en/pages' in detail
        assert '0001' not in detail and 'On this site' not in detail and '本站發布' not in detail
        assert 'fixture-project/' in read('zh/projects') and 'fixture-project/' in read('en/projects')
        assert 'fixture-project/' not in read('')
        home = json.loads((work / 'data/home.json').read_text())
        home['blocks'].append({'id':'empty-rehearsal', 'title':{'en':'Empty rehearsal', 'zh':'空區塊演練'}, 'items':[], 'publications':[]})
        home['blocks'][1]['items'] = ['fixture-project']
        write_json(work / 'data/home.json', home)
        build()
        assert 'fixture-project/' in read('')
        assert 'id="empty-rehearsal"' not in read('')
        assert all('fixture-project/' not in read(route) for route in ('en', 'zh'))
        before = stage('D1: project + listing + explicit home selection', original)
        passed('D1: project archetype with description and two labeled links, no date/body, optional home selection')

        project.write_text(project.read_text().replace('topics: []', 'topics: [methods-test, exchange-test]'))
        for lang in ('en', 'zh'):
            for topic in ('methods-test', 'exchange-test'):
                write_page(work / 'content' / lang / 'topics' / topic / '_index.md', f'title: {topic}\ntranslationKey: topic-{topic}\npublicationRefs: [rehearsal-paper]')
        write_page(work / 'content/zh/notes/topic-note.md', 'title: 隔離主題筆記\nslug: topic-note\ntranslationKey: topic-note\ndescription: 隔離筆記\ntopics: [methods-test]', '這是可拋棄的技術演練。')
        paper = {'id':'rehearsal-paper', 'publish':True, 'title':'Isolated reference rehearsal', 'authors':['Rehearsal A','Rehearsal B'], 'year':2026, 'kind':'preprint', 'status':'preprint', 'links':{}}
        original_publications = json.loads((work / 'data/publications.json').read_text())
        write_json(work / 'data/publications.json', original_publications + [paper])
        build()
        for topic in ('methods-test', 'exchange-test'):
            assert 'href="/revision-test/zh/projects/fixture-project/"' in read('zh/topics/' + topic)
            assert 'Isolated reference rehearsal' in read('zh/topics/' + topic)
        assert 'topic-note/' in read('zh/topics/methods-test')
        project.write_text(project.read_text().replace('隔離演練的簡介與連結，並非真實成果。', '同一來源更新的隔離簡介。'))
        paper['title'] = 'Updated authoritative reference'
        write_json(work / 'data/publications.json', original_publications + [paper])
        build()
        for topic in ('methods-test', 'exchange-test'):
            assert '同一來源更新的隔離簡介。' in read('zh/topics/' + topic)
            assert 'Updated authoritative reference' in read('zh/topics/' + topic)
        assert 'Updated authoritative reference' in read('en/research')
        assert 'Updated authoritative reference' in read('en/academic') and 'Updated authoritative reference' in read('zh/academic')
        before = stage('D2: multi-topic content and authoritative publication references', before)
        passed('D2: two topic indexes, mixed content types, one description update and one publication update propagate')

        for lang, title in (('en', 'Field records'), ('zh', '現場記錄')):
            write_page(work / 'content' / lang / 'field-records-test/_index.md', f'title: {title}\ntranslationKey: field-records-test')
        subprocess.run([binary, 'new', 'content', '--kind', 'default', 'content/en/field-records-test/record-test.md', '--cacheDir', str(work / '.cache/hugo')], cwd=work, check=True, capture_output=True)
        record = work / 'content/en/field-records-test/record-test.md'
        record.write_text(record.read_text().replace('REPLACE — 請填入原文標題', 'Isolated field record').replace('description: ""', 'description: Short record description.').replace('draft: true', 'draft: false').replace('placeholder: true', 'placeholder: false').replace('related: []', 'related: [fixture-project]').replace('topics: []', 'topics: [methods-test]') + '\nA short, isolated field record.\n')
        nav = json.loads((work / 'data/navigation.json').read_text())
        nav.append({'page':'field-records-test', 'label':{'en':'Field records','zh':'現場記錄'}, 'whenContent':True})
        write_json(work / 'data/navigation.json', nav)
        build()
        assert 'Isolated field record' in read('en/field-records-test')
        assert 'A short, isolated field record.' in read('en/field-records-test/record-test')
        assert 'fixture-project/' in read('en/field-records-test/record-test')
        assert 'field-records-test/' in read('')
        before = stage('D3: unknown section using default archetype and navigation data only', before)
        assert all(k.startswith(('content/', 'data/navigation.json')) for k in changes['D3: unknown section using default archetype and navigation data only'])
        passed('D3: new field-records-test type without editing home/header/list/detail templates')

        translated = work / 'content/en/projects/fixture-project.md'
        translated.parent.mkdir(parents=True, exist_ok=True)
        translated.write_text(project.read_text().replace('隔離演練專案', 'Isolated project introduction').replace('同一來源更新的隔離簡介。', 'An isolated introduction for translation testing.'))
        build()
        assert 'hreflang="en" href="https://example.invalid/revision-test/en/projects/fixture-project/"' in read('zh/projects/fixture-project')
        assert 'hreflang="zh-Hant" href="https://example.invalid/revision-test/zh/projects/fixture-project/"' in read('en/projects/fixture-project')
        home['blocks'][1]['items'] = []
        write_json(work / 'data/home.json', home)
        for path in (project, translated):
            path.write_text(path.read_text().replace('archived: false', 'archived: true'))
        build()
        assert 'fixture-project/' not in read('')
        for lang in ('en', 'zh'):
            assert 'fixture-project/' in read(lang + '/projects')
            assert 'fixture-project/' in read(lang + '/topics/methods-test')
            assert ('Archived' if lang == 'en' else '已封存') in read(lang + '/projects/fixture-project')
        for lang, form in (('en','introduction'),('zh','full')):
            write_page(work / 'content' / lang / 'writing/summary-rehearsal.md', f'title: Isolated {form}\nslug: summary-rehearsal\ntranslationKey: summary-rehearsal\nformat: {form}', 'Isolated text. No author work.')
        build()
        assert 'hreflang="zh-Hant"' not in read('en/writing/summary-rehearsal')
        assert 'hreflang="en"' not in read('zh/writing/summary-rehearsal')
        before = stage('D4: actual introduction translation, deselection, archive, summary-versus-full-text guard', before)
        passed('D4: reciprocal translation, stable URLs, archive and removal from home; summary is not full-text translation')

        profile = json.loads((work / 'data/profile.json').read_text())
        for field in ('name', 'role', 'affiliation', 'research', 'intro'):
            profile[field] = {'en':'Rehearsal ' + field, 'zh':'隔離演練' + field}
        profile.update(cv='files/cv.pdf', cvLanguage='en', email='rehearsal@example.invalid')
        (work / 'static/files').mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / 'tests/fixtures/static/fixtures/sample-cv.pdf', work / 'static/files/cv.pdf')
        write_json(work / 'data/profile.json', profile)
        build()
        for route, lang in (('', 'en'),('', 'zh'),('en/about','en'),('zh/about','zh')):
            text = read(route)
            for field in ('name','role','affiliation','research'):
                if route == '' and field in ('role', 'affiliation') and lang not in home.get('identityFactLanguages', ['en', 'zh']):
                    assert profile[field][lang] not in text
                else:
                    assert profile[field][lang] in text
            assert '/revision-test/files/cv.pdf' in text and 'mailto:rehearsal@example.invalid' in text
        assert profile['name']['zh'] in read('') and '英文' in read('zh/about')
        before = stage('B5: one shared profile file plus actual test CV asset', before)
        passed('B5: one profile edit updates the bilingual home and both About pages; CV language is explicit')

        # Missing translations stay empty on the home; About shows the real original.
        profile['research']['zh'] = ''
        profile['intro']['zh'] = ''
        write_json(work / 'data/profile.json', profile)
        writing = work / 'content/zh/writing/summary-rehearsal.md'
        writing.write_text(writing.read_text().replace('format: full', 'format: full\nbyline: true\nworkDate: "2020 年 3 月"\nworkDateLabel: 日期\ncopyright: true'))
        build()
        common = read('')
        import re
        summary = common.split('class="research-summary', 1)[1].split('class="identity-actions', 1)[0]
        assert re.search(r'<div lang="zh-Hant">\s*</div>', summary)
        assert 'Rehearsal research' in read('zh/about') and '原文 · 英文' in read('zh/about')
        research_block = re.search(r'<div class="profile-research">(.*?)</ul>', read('zh/about'), re.S).group(1)
        assert '研究方向：' in research_block and '<div lang="en">' in research_block and '<li>Rehearsal research</li>' in research_block
        assert '原文' not in research_block and 'Research Interest:' not in research_block
        assert 'Research Interest:' in summary and '研究方向：' not in summary
        article = read('zh/writing/summary-rehearsal')
        assert 'class="article-byline"' in article and '隔離演練name' in article
        assert '日期：2020 年 3 月' in article and '保留所有權利。' in article
        profile['publish_ready'] = True
        write_json(work / 'data/profile.json', profile)
        commands.validate_source(work, release=True, base_url='https://confirmed-target.example.edu/')
        passed('home translation blanks, About original fallback, one-language research readiness, author/date/copyright')

        # Section introductions also use the actual original until translated.
        with (work / 'content/en/field-records-test/_index.md').open('a') as intro:
            intro.write('\nEnglish-only section introduction rehearsal.\n')
        build()
        assert 'English-only section introduction rehearsal.' in read('zh/field-records-test')
        assert 'class="prose" lang="en"' in read('zh/field-records-test')
        with (work / 'content/zh/field-records-test/_index.md').open('a') as intro:
            intro.write('\n已提供的中文欄目介紹演練。\n')
        build()
        assert '已提供的中文欄目介紹演練。' in read('zh/field-records-test')
        assert 'English-only section introduction rehearsal.' not in read('zh/field-records-test')
        passed('section introduction original fallback and replacement by a supplied translation')

        # Explicit item order and block order are data, not dates or content type conditions.
        home['blocks'][0]['items'] = ['fixture-project', 'record-test']
        home['blocks'].append({'id':'extra','title':{'en':'Extra selections','zh':'其他選輯'},'items':['topic-note'],'publications':[]})
        write_json(work / 'data/home.json', home)
        build()
        common = read('')
        assert common.index('projects/fixture-project/') < common.index('field-records-test/record-test/')
        assert common.index('id="research"') < common.index('id="extra"')
        home['blocks'].reverse()
        home['blocks'][-1]['items'].reverse()
        write_json(work / 'data/home.json', home)
        build()
        common = read('')
        assert common.index('id="extra"') < common.index('id="research"')
        assert common.index('field-records-test/record-test/') < common.index('projects/fixture-project/')
        for block in home['blocks']:
            block['items'] = []
        write_json(work / 'data/home.json', home)
        record.write_text(record.read_text().replace('featured: false', 'featured: true').replace('featuredOrder: 50', 'featuredOrder: 5'))
        translated.write_text(translated.read_text().replace('featured: false', 'featured: true').replace('featuredOrder: 50', 'featuredOrder: 10'))
        build()
        common = read('')
        assert common.index('field-records-test/record-test/') < common.index('projects/fixture-project/')
        translated.write_text(translated.read_text().replace('homeBlock: selected', 'homeBlock: extra'))
        build()
        common = read('')
        assert common.index('id="extra"') < common.index('projects/fixture-project/') < common.index('id="selected"')
        passed('home block and selection ordering changes data only')
        # A readiness toggle cannot compensate for missing confirmed identity.
        profile['publish_ready'] = True
        profile['role']['en'] = ''
        write_json(work / 'data/profile.json', profile)
        try:
            commands.validate_source(work, release=True, base_url='https://confirmed-target.example.edu/')
        except ValueError as error:
            assert 'academic role' in str(error)
        else:
            raise AssertionError('Missing academic role was accepted for release')
        passed('release rejects missing academic identity even when publish_ready is true')

        stage('Home order: configurable blocks and item order', before)
        assert all(snapshot(work)[k] == v for k,v in original.items() if k.startswith(('layouts/', 'assets/')))

    if not json.loads((root / 'data/profile.json').read_text())['publish_ready']:
        try:
            commands.validate_source(root, release=True, base_url='https://confirmed-target.example.edu/')
        except ValueError as error:
            assert 'Publication is disabled' in str(error)
            passed('readiness remains blocked until publication confirmation')
        else:
            raise AssertionError('Unconfirmed profile passed the release gate')
    else:
        commands.validate_source(root, release=True, base_url='https://confirmed-target.example.edu/')
        passed('confirmed profile passes local readiness validation without publishing')
    report = {'checks':checks, 'exercise_file_changes':changes, 'external_link_labels_and_hrefs':'PASS', 'external_link_reachability':'NOT RUN', 'public_deployment':'NOT RUN'}
    (root / '.cache/revision-checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    return checks

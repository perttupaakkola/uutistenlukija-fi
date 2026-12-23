#!/usr/bin/env python3
"""Reintroduce the sixteen named 22 December faults in an isolated scratch bundle.

Input bundle is only read. Each mutation is a file change restored before the
next case, with before/after hashes and actual cropped evidence. One Chromium.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time

try:
    from . import reader_check as r
except ImportError:
    import reader_check as r


def atomic_text(path, text):
    replacement = path.with_name(path.name + '.reader-tmp')
    replacement.write_text(text)
    replacement.replace(path)  # Break the scratch hardlink before writing.


def css(html, text):
    return html.replace('</head>', '<style data-reader-mutation>' + text + '</style></head>')


def run_proof(source, output):
    started = time.monotonic()
    source, output = Path(source).resolve(), Path(output).resolve()
    for value in (source,output):
        for protected in (Path('/home/pertt/.local/share/uutistenlukija'),Path('/home/pertt/work/uutistenlukija')):
            if value==protected or protected in value.parents:
                raise ValueError('Proof input and output must be scratch, never production')
    if not (source/'index.html').is_file():
        raise ValueError('Proof input must be a built site folder')
    if source == output or source in output.parents or output in source.parents:
        raise ValueError('Proof output must be outside the input build')
    if Path('/home/pertt/.local/share/uutistenlukija') in output.parents:
        raise ValueError('Proof output must be scratch')
    output.mkdir(parents=True, exist_ok=True)
    root = output / 'mutated-site'
    live_root=output/'live-site'
    if root.exists():
        raise ValueError('Use a new proof output; existing evidence is never overwritten')
    shutil.copytree(source, root, copy_function=os.link)
    shutil.copytree(source, live_root, copy_function=os.link)
    now = datetime(2026, 12, 23, 14, 30, tzinfo=timezone.utc)
    rows = []
    with r.serve(root) as base, r.serve(live_root) as live_base, r.chromium() as cdp:
        cdp.call('Network.setCacheDisabled',{'cacheDisabled':False})
        pages = r.discover(base, root)
        facts = json.loads((root/'data/current-facts.json').read_text())
        weather = json.loads((root/'mvp-assets/header-data.json').read_text())
        municipalities = json.loads((root/'mvp-assets/oma-kunta.json').read_text())['municipalities']
        warning_town = next(m for m in municipalities if weather['warnings']['regions'].get(m['region_code']))
        def page(kind):
            return next(p['path'] for p in pages if p['type'] == kind)
        moon = '/oppaat/taysikuu-2026-2027/'
        tax = '/oppaat/verokortti-2027/'
        municipal = '/oppaat/kunnallisvero-2027/'
        road = None
        for file in sorted((root/'uutiset').glob('*/index.html')):
            text = file.read_text()
            ids = re.findall(r'GUID\d+', text)
            if 'article-status' in text and any(i in facts.get('roads', {}) for i in ids):
                road = '/' + str(file.parent.relative_to(root)) + '/'
                break
        compressed = '.oma-kunta-table table{min-width:0!important;table-layout:fixed!important;width:100%!important}' \
                     '.oma-kunta-table th,.oma-kunta-table td{white-space:normal!important;overflow-wrap:anywhere!important;word-break:break-all!important;hyphens:none!important}'
        cases = [
            ('stories H3', '/lahteet/', 'sources', 390, 'light', 'hidden-text', lambda h: css(h,'.portal-feed-item p{display:none!important}')),
            ('chrome D1', '/', 'front', 390, 'light', 'control-sticky-header', lambda h: css(h,'body{overflow-x:hidden!important}')),
            ('chrome D3', '/', 'front', 390, 'dark', 'light-dark-surface', lambda h: h.replace('background:#101214!important', 'background:#fffdf9!important')),
            ('tools T4', '/oma-kunta/', 'municipality', 390, 'light', 'fragmented-words', lambda h: css(h,compressed)),
            ('tools T2', '/oma-kunta/#'+warning_town['slug'], 'municipality-town', 390, 'light', 'unsupported-warning-promise', None),
            ('guides H1', municipal, 'guide', 390, 'light', 'inaccessible-table', lambda h: css(h,'.guide-lookup:before,.guide-lookup:after,.guide-summary-table:before,.guide-summary-table:after{content:none!important}').replace('Vieritä','Lue').replace('vieritä','lue').replace('tabindex="0"','tabindex="-1"')),
            ('guides H2', moon, 'guide', 390, 'light', 'expired-promise', lambda h: re.sub(r'(<p class="lead">)Seuraava täysikuu on.*?(</p>)',r'\1Seuraava täysikuu on maanantaina 26. lokakuuta 2026 kello 6.11 Suomen aikaa.\2', h, count=1)),
            ('quality Q1', '/oma-kunta/', 'municipality', 320, 'light', 'fragmented-words', lambda h: css(h,compressed)),
            ('quality Q2', tax, 'guide', 390, 'light', 'inaccessible-table', lambda h: css(h,'.guide-summary-table{max-height:34rem!important;overflow:hidden!important}')),
            ('quality Q4', '/', 'front', 390, 'light', 'oversized-image', lambda h: re.sub(r'\s(?:srcset|sizes)="[^"]*"', '', h)),
            ('search D5', '/haku/?q=kela', 'search-results', 390, 'light', 'control-search-back', None),
            ('stories H1', road, 'alert', 390, 'light', 'expired-road', lambda h: re.sub(r'<section class="article-status[^>]*>.*?</section>', '', h, count=1, flags=re.S)),
            ('light box', tax, 'guide', 390, 'light', 'nonwhite-light-surface', lambda h: css(h,'main .lead{background:#fffdf9!important}')),
            ('phone table cut', tax, 'guide', 390, 'light', 'inaccessible-table', lambda h: css(h,'@media(max-width:500px){.guide-summary-table{max-height:120px!important;overflow:hidden!important}}')),
            ('yesterday promise', moon, 'guide', 390, 'light', 'expired-promise', lambda h: re.sub(r'(<p class="lead">).*?(</p>)',r'\1Seuraava täysikuu on 22.12.2026.\2',h,count=1,flags=re.S)),
            ('menu cannot close', '/', 'front', 390, 'light', 'control-menu', lambda h: h.replace('</body>', '<script>document.addEventListener("keydown",e=>{if(e.key==="Escape"){e.stopImmediatePropagation();e.preventDefault()}},true);document.addEventListener("click",e=>{if(e.target.closest("#menu-close")){e.stopImmediatePropagation();e.preventDefault()}},true)</script></body>')),
        ]
        for name, path, kind, width, theme, expected, mutate in cases:
            row = {'fault': name, 'page': path, 'width': width, 'theme': theme, 'expected_rule': expected}
            if not path:
                rows.append(dict(row, refused_for_right_reason=False, reason='Required real route unavailable'))
                continue
            route = path.split('?')[0].split('#')[0]
            file = root / (route.lstrip('/') + 'index.html')
            original = file.read_text()
            input_original = original
            live_file=live_root/file.relative_to(root)
            live_original=live_file.read_text()
            if name == 'chrome D3' and 'class="portal-newsletter"' not in original:
                # The current renderer removed this component. Restore its exact
                # old semantic markup as a sound baseline before changing only
                # its surface colour. Never let a no-op selector satisfy proof.
                component = '<section class="portal-newsletter" style="background:#101214!important"><h2>Seuraa uutisia</h2><p>Lue uusimmat jutut verkkosivulla tai seuraa RSS-syötettä.</p><a href="/rss.xml">RSS-syöte</a></section>'
                original = original.replace('</main>',component+'</main>')
                atomic_text(file,original)
                atomic_text(live_file,original)
                row['scaffold'] = 'Restored exact RSS component markup from design baseline 3b55192d7818214090f350fe7a210ddd84a05284; only its colour is mutated.'
            mutated_file, mutated_original = file, original
            restore_text = input_original
            if name in ('tools T2', 'search D5'):
                stem = 'oma-kunta.js' if name == 'tools T2' else 'search.js'
                script = next(a['src'] for tag,a in r.Document(original).tags if tag=='script' and a.get('src','').endswith('/'+stem))
                mutated_file = root / script.lstrip('/')
                mutated_original = mutated_file.read_text()
                restore_text = mutated_original
                if name == 'tools T2':
                    changed = re.sub(r'var warnings = activeWarningsFor\([^;]+;', 'var warnings = [];', mutated_original)
                    changed = changed.replace('Ei s\\u00e4\\u00e4varoituksia alueella (','Ei voimassa olevia s\\u00e4\\u00e4varoituksia alueella (')
                else:
                    changed = re.sub(r'if \(window.addEventListener\) window.addEventListener\("pageshow", function \(\) \{.*?\n  \}\);', '', mutated_original, flags=re.S)
            else:
                changed = mutate(original)
                if name == 'quality Q4':
                    # Remove renditions as the original live fault did: src stays the full reviewed image.
                    pass
            row.update(file=str(mutated_file.relative_to(root)), before_sha256=hashlib.sha256(mutated_original.encode()).hexdigest(),
                       after_sha256=hashlib.sha256(changed.encode()).hexdigest())
            def measure(origin):
                r.navigate(cdp, origin + path, width, theme, now=now)
                cdp.evaluate('window.__readerFacts='+json.dumps(facts))
                if name == 'tools T2':
                    r.wait(cdp, 'document.querySelector("#oma-kunta-card")?.innerText.includes('+json.dumps(warning_town['name'])+')')
                m = cdp.evaluate(r.RULES)
                found = m['findings'] + r.date_findings(m['dates'], now)
                if name in ('chrome D1', 'search D5','menu cannot close'):
                    found += r.interaction(cdp, {'type':kind}, width, output / name.replace(' ','-'))[0]
                for finding in found:
                    finding.update(type=kind,page=path,width=width,theme=theme,media='screen')
                    if not finding.get('component'):
                        finding['component']=cdp.evaluate('window.__readerComponent?.(document.querySelector('+json.dumps(finding.get('selector','main'))+'))') or finding['selector']
                return found
            # Each release starts with a fresh browser profile. Clear between
            # pairs; inside a pair keep HTTP caching on, with independent sound
            # and faulty origins exactly as the production release hook does.
            cdp.call('Network.clearBrowserCache')
            baseline = measure(live_base)
            if name == 'tools T2':
                row['actual_warning_count_before'] = cdp.evaluate("document.querySelectorAll('.oma-kunta-warnings li').length")
            try:
                atomic_text(mutated_file, changed)
                findings = measure(base)
                regressions,remaining=r.release_decision(findings,baseline)
                matching = [f for f in regressions if f['rule'] == expected]
                row['comparison']='live=sound scratch build; candidate=one mutation; component regression policy'
                row['baseline_expected_samples']=sum(f.get('count',1) for f in baseline if f['rule']==expected)
                row['candidate_expected_samples']=sum(f.get('count',1) for f in findings if f['rule']==expected)
                if name == 'quality Q2':
                    matching = [f for f in matching if any(s.get('vertical') for s in f.get('samples', []))]
                row['baseline_expected_count'] = len([f for f in baseline if f['rule']==expected])
                row['mutation_applied'] = changed != mutated_original
                # The preexisting small-target faults cannot satisfy a mutation proof.
                row['refused_for_right_reason'] = bool(matching) and row['mutation_applied'] and row['candidate_expected_samples']>row['baseline_expected_samples']
                if name == 'tools T2':
                    row['refused_for_right_reason'] = row['refused_for_right_reason'] and row['actual_warning_count_before'] > 0
                row['findings'] = matching
                row['screenshot'] = matching[0].get('screenshot') if matching and matching[0].get('screenshot') else r.screenshot(cdp, output, name.replace(' ','-'), matching[0].get('box') if matching else None)
            except Exception as exc:
                row.update(refused_for_right_reason=False, reason=str(exc))
            finally:
                atomic_text(mutated_file, restore_text)
                if live_file.read_text()!=live_original:atomic_text(live_file,live_original)
            row['restored'] = mutated_file.read_text() == restore_text
            row['baseline_restored']=live_file.read_text()==live_original
            row['http_cache']='enabled; separate sound/faulty origins; cleared before each pair'
            rows.append(row)
            print(name, 'REFUSED' if row['refused_for_right_reason'] else 'MISSED', flush=True)
    report = {'ok': all(x['refused_for_right_reason'] for x in rows) and len(rows)==16 and all(x.get('restored') and x.get('baseline_restored') for x in rows),
              'caught': sum(x['refused_for_right_reason'] for x in rows), 'total':len(rows),
              'elapsed_seconds':round(time.monotonic()-started,3), 'cases':rows}
    (output/'proof.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    return report


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    report=run_proof(args.source,args.output)
    print(json.dumps({k:v for k,v in report.items() if k!='cases'}))
    raise SystemExit(0 if report['ok'] else 1)

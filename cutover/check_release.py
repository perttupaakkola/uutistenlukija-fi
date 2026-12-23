"""Check the exact reviewed static bundle, never invoke the model or publisher."""
import hashlib
import json
from pathlib import Path
import sys
# The actual script invocation starts with cutover/ on sys.path.
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from news_mvp import bundle_io, hosting, responsive, slugs, text_only
from news_mvp.release_contract import deployment_media, check_article, check_related_thumbnails


@bundle_io.cached_reads
def check(root, receipt):
    root = Path(root).resolve()
    capacity = hosting.check_hosting(root)
    if receipt.get('public_release_authorized') is not True or receipt.get('hermes_step') != 5:
        raise ValueError('Public release has not been authorized')
    if receipt.get('origin') != 'https://uutistenlukija.fi' or receipt.get('ga4_id') != 'G-35XERS8V6J':
        raise ValueError('Canonical site/analytics identity changed')
    binding=deployment_media(receipt)
    site_refresh = receipt.get('release_kind') == 'site_refresh'
    canonical = None
    if receipt.get('schema_version') == 3:
        canonical = binding['amendment']['public_metadata']['canonical']
        article_file = canonical.removeprefix('https://uutistenlukija.fi/').rstrip('/')+'/index.html'
        if receipt.get('new_article_files') != [article_file] or article_file not in receipt.get('files', {}):
            raise ValueError('Amendment requires exact nonempty canonical article list')
    if text_only.REVIEW_SHA in binding:
        canonical = receipt['origin'] + '/' + slugs.receipt_article_file(receipt).removesuffix('index.html')
    if canonical is None and site_refresh:
        canonical = receipt['origin'] + '/' + slugs.receipt_article_file(receipt).removesuffix('index.html')
    files=receipt['files']
    if not files or 'index.html' not in files:
        raise ValueError('Missing release files')
    actual={str(p.relative_to(root)) for p in root.rglob('*') if p.is_file()}
    if actual != set(files):
        raise ValueError('Release file set changed')
    slugs.check_frozen_aliases(root)
    for name,sha in files.items():
        file=root/name
        if not file.resolve().is_relative_to(root) or hashlib.sha256(bundle_io.read_bytes(file)).hexdigest()!=sha:
            raise ValueError('Release bytes changed: '+name)
    article_files = receipt['new_article_files']
    if site_refresh:
        anchor = receipt['anchor_article_file']
        if (receipt.get('schema_version') != 4 or article_files != [] or
                anchor not in files or
                receipt.get('style_sha256') != files.get('mvp-assets/style.css')):
            raise ValueError('Site refresh requires its exact anchor and stylesheet')
        article_files = [anchor]
        if 'amendment' in binding:
            canonical = binding['amendment']['public_metadata']['canonical']
    for name in ['index.html']+article_files:
        data=bundle_io.read_text(root/name)
        if any(s in data for s in ('noindex,nofollow','Yksityinen esikatselu','keksitty uutinen','example.invalid')):
            raise ValueError('Private or fixture page in public release')
    if binding['image_sha256'] is not None:
        image='mvp-assets/'+binding['image_sha256']+'.jpg'
        if image not in files or files[image]!=binding['image_sha256']:
            raise ValueError('Required reviewed image missing from bundle')
    if receipt.get('schema_version') in (2, 3, 4, text_only.SCHEMA):
        from news_mvp import current_facts
        facts = json.loads(bundle_io.read_text(root / current_facts.FILE)) if current_facts.FILE in files else None
        if facts and facts['header_sha256'] != files.get('mvp-assets/header-data.json'):
            raise ValueError('Current facts/header manifest mismatch')
        for name in article_files:
            html = bundle_io.read_text(root/name)
            projected = current_facts.article_packet(receipt['packet'], html, facts)
            check_article(html,receipt['packet'],receipt['draft'], canonical=canonical,
                          status_projection=projected.get('article_status') if projected != receipt['packet'] else None)
    def related_target(href):
        name = href.lstrip('/')+'index.html'
        if name not in files:
            raise ValueError('Related story is absent from release')
        return bundle_io.read_text(root/name)
    reviewed = {}
    if "draft" in receipt:
        reviewed = {name: receipt["draft"].get("image") for name in article_files}
    corrections = receipt.get('source_corrections', {})
    corrected_files = {r['view']['route'][1:] + 'index.html' for r in corrections.values()}
    if corrections:
        from news_mvp.source_amendment import check_surfaces
        for record in corrections.values():
            check_surfaces(root, record, files)
            view = record['view']
            reviewed[view['route'][1:] + 'index.html'] = view['draft']['image']
    for name in files:
        if name.startswith('uutiset/') and name.endswith('/index.html'):
            article = bundle_io.read_text(root/name)
            if ('data-source-correction="1"' in article) != (name in corrected_files):
                raise ValueError('Missing or unexpected reviewed source correction')
            check_related_thumbnails(article,related_target)
    if receipt.get('image_backfill'):
        from news_mvp.backfill import validate_records
        from news_mvp.editorial import digest
        if digest(receipt['image_backfill'])!=receipt.get('image_backfill_sha256'):
            raise ValueError('Archive correction receipt changed')
        validate_records(root,receipt['image_backfill'])
        reviewed.update({row["article_file"]: row["draft"].get("image")
                         for row in receipt["image_backfill"]})
    responsive.check_bundle(root, files, reviewed)
    if 'hosting' in receipt and receipt['hosting'].get('capacity') != capacity:
        raise ValueError('Hosting receipt usage differs from final bundle')
    return len(files)


if __name__=='__main__':
    import sys
    print(check(sys.argv[1],json.loads(bundle_io.read_text(Path(sys.argv[2])))))

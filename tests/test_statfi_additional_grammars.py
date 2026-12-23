"""Independent value transcription, source uncertainty and unchanged v1 pixels."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest
import tempfile
from unittest.mock import patch
from news_mvp import statfi_charts as charts
from news_mvp.statfi_chart_grammars import render_new

ROOT=Path(__file__).parent/'fixtures/statfi_charts'


class AdditionalStatfiGrammars(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.items=json.loads((ROOT/'additional-releases.json').read_text())

    def test_all_new_series_match_independently_transcribed_values(self):
        for item in self.items:
            with self.subTest(index=item['index']):
                if item['expected'] is None:
                    with self.assertRaises(charts.NoChart):charts.evidence(item['packet'],item['draft'])
                    continue
                data=charts.evidence(item['packet'],item['draft'])['data']
                self.assertEqual([p['value'] for p in data['points']],item['expected'])
                self.assertTrue(data['group']);self.assertTrue(data['grammar'])
                raw=charts.render(data);self.assertEqual(raw[:2],b'\xff\xd8')
                for point in data['points']:
                    self.assertIn(point['quote'],item['packet']['sources'][0]['text'])
                    # A decrease stated in words is quoted with a minus sign, not calculated.
                    calculated = bool(point['derived']) and point['derived']['operation'] != 'negate'
                    self.assertEqual('(laskettu)' in point['label'], calculated)

    def test_large_numbers_use_finnish_thousands_spacing(self):
        from news_mvp.statfi_chart_grammars import shown
        self.assertEqual([shown(v) for v in ('16920', '-7667', '2628000', '296', '13.4')],
                         ['16 920', '-7 667', '2 628 000', '296', '13,4'])

    def test_every_legacy_supported_chart_keeps_identical_raster(self):
        expected=json.loads((ROOT/'legacy-raster-sha256.json').read_text())
        old=json.loads((ROOT/'releases.json').read_text())
        for item in old:
            data=charts.evidence(item['packet'],item['draft'])['data']
            self.assertNotIn('grammar',data)
            self.assertEqual(hashlib.sha256(charts.render(data,version=charts.LEGACY_VERSION)).hexdigest(),expected[str(item['index'])])

    def test_wrong_population_period_number_or_adjustment_refuses(self):
        for item in self.items:
            if item['expected'] is None:continue
            source=item['packet']['sources'][0]['text'];title=item['draft']['title']
            for heading in ['Naisten '+title,title+' (2025)',title+' trendi',
                            title+' (kausitasoitettu)',title+' Helsingissä']:
                with self.subTest(index=item['index'],title=heading),self.assertRaises(charts.NoChart):
                    charts.extract(source,heading)

    def test_conflicting_wage_release_and_single_gdp_level_do_not_plot(self):
        for item in self.items:
            if item['index'] in [63,98,109]:
                with self.assertRaises(charts.NoChart):charts.evidence(item['packet'],item['draft'])

    def test_no_table_cells_or_unquoted_invented_comparison(self):
        for item in self.items:
            if item['expected'] is None:continue
            source=item['packet']['sources'][0]['text'];title=item['draft']['title']
            data=charts.extract(source,title);quote=data['points'][-1]['quote']
            # Removing prose support must not recover values from concatenated tables.
            with self.subTest(index=item['index']),self.assertRaises(charts.NoChart):
                charts.extract(source.replace(quote,'2025/2026 123456'),title)

    def test_render_refuses_missing_or_overlong_population(self):
        item=self.items[0];data=charts.evidence(item['packet'],item['draft'])['data']
        data['group']='x'*200
        with self.assertRaises(charts.NoChart):render_new(data)

    def test_monthly_15_74_raw_rate_never_uses_youth_or_trend(self):
        source=json.loads((ROOT/'releases.json').read_text())[-1]['packet']['sources'][0]['text']
        title='Työttömyysaste laski 9,6 prosenttiin marraskuussa'
        data=charts.extract(source,title)
        self.assertEqual([p['value'] for p in data['points']],['9.7','9.6'])
        self.assertIn('15–74',data['group']);self.assertEqual(data['grammar'],'unemployment-month-v1')
        for heading in [title.replace('9,6','10,6'),title.replace('laski','nousi'),
                        title+' (20–64-vuotiaat)',title+' trendi']:
            with self.assertRaises(charts.NoChart):charts.extract(source,heading)

    def test_population_subtitle_change_is_versioned_and_legacy_evidence_survives(self):
        item=json.loads((ROOT/'releases.json').read_text())[0]
        old=charts.evidence(item['packet'],item['draft'],version=charts.LEGACY_VERSION)
        current=charts.evidence(item['packet'],item['draft'])
        self.assertEqual(old['data'],current['data'])
        self.assertEqual(old['version'],charts.LEGACY_VERSION)
        self.assertEqual(current['version'],charts.VERSION)
        self.assertNotEqual(charts.render(old['data'],version=charts.LEGACY_VERSION),
                            charts.render(current['data']))
        new=self.items[0]
        with self.assertRaises(charts.NoChart):
            charts.evidence(new['packet'],new['draft'],version=charts.LEGACY_VERSION)

    def test_legacy_nationwide_release_contract_and_exact_pixels_still_validate(self):
        from news_mvp import imagery
        from news_mvp.editorial import digest
        from news_mvp.release_contract import media
        from image_helpers import approved_pixel_review
        item=deepcopy(json.loads((ROOT/'releases.json').read_text())[0])
        packet,draft=item['packet'],item['draft']
        data=charts.evidence(packet,draft)['data']
        current_raw=charts.render(data)
        current_review=approved_pixel_review(current_raw,draft,generated=False)
        current_review['chart_data_sha256']=digest(data)
        with tempfile.TemporaryDirectory() as state,patch.object(imagery,'review_pixels',return_value=current_review):
            image=charts.prepare(packet,draft,state)
        raw=charts.render(data,version=charts.LEGACY_VERSION);sha=charts.sha(raw)
        image['chart_provenance']['version']=charts.LEGACY_VERSION
        image['chart_provenance']['rendered_sha256']=sha
        image['chart_provenance_sha256']=digest(image['chart_provenance'])
        image.update(sha256=sha,local_path=f'media/{sha}.jpg',
                     url=f'https://uutistenlukija.fi/media/{sha}.jpg',pixels=imagery.verify(raw))
        image['pixel_review']=approved_pixel_review(raw,draft,generated=False)
        image['pixel_review']['chart_data_sha256']=digest(data)
        packet['image']=image;draft['image']=image
        charts.validate_rendered(image,raw)
        self.assertEqual(media(packet,draft,policy_gate=False)['data_chart'],image)

        # main briefly emitted the population subtitle with the old version tag.
        # Its already reviewed bytes must survive too, without accepting any
        # other raster or allowing new grammars to use that historical tag.
        raw=current_raw;sha=charts.sha(raw)
        image['chart_provenance']['rendered_sha256']=sha
        image['chart_provenance_sha256']=digest(image['chart_provenance'])
        image.update(sha256=sha,local_path=f'media/{sha}.jpg',
                     url=f'https://uutistenlukija.fi/media/{sha}.jpg',pixels=imagery.verify(raw))
        image['pixel_review']=approved_pixel_review(raw,draft,generated=False)
        image['pixel_review']['chart_data_sha256']=digest(data)
        charts.validate_rendered(image,raw)
        with self.assertRaises(ValueError):charts.validate_rendered(image,raw+b'changed')

    def test_quarterly_prose_cannot_be_presented_as_monthly_or_another_quarter(self):
        for item in self.items:
            if item['index'] not in [7,53,77]:continue
            source=item['packet']['sources'][0]['text'];title=item['draft']['title']
            for heading in [title+' elokuussa',title+' Q4',title+' ensimmäisellä neljänneksellä']:
                with self.subTest(index=item['index'],title=heading),self.assertRaises(charts.NoChart):
                    charts.extract(source,heading)

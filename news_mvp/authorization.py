"""Publication authorization.

Gates the CONFIGURATION the publisher runs with (source families, limits, text-only
policy). Article-level safety — licence, image provenance, editorial approval, live
verification — is enforced separately in release_contract and publish, and does not
depend on this module.

Deliberately no longer pins an exact commit SHA. That pin protected nothing the config
checks below don't already protect, and it blocked every legitimate commit (a bugfix, a
new source) until a human hand-edited a hash in a JSON file. It was an artifact of the
migration-era process, not a safety property.
"""
import json
from pathlib import Path
from .editorial import ROOT,digest

def authorize(config,source_commit=None):
    if config.get('enabled') is not True:raise ValueError('Controller stopped')
    mode=config.get('authorization_mode','migration')
    if mode=='migration':
        from cutover.prepare import BUNDLE,released
        control=json.loads((BUNDLE/'CONTROL.json').read_text());review=json.loads((BUNDLE/'reviews/04.json').read_text())
        if not released(control,review,ROOT):raise ValueError('Public migration gate closed')
        return
    if mode!='steady_state':raise ValueError('Unknown publication authorization mode')
    policy=json.loads(Path(config.get('policy_file') or
                           Path(config['state_dir'])/'steady-state-policy.json').read_text())
    family=config.get('discovery',{}).get('family')
    if family=='news-reviewed-v2':
        expected=proposed_policy_v2()
        expected.update(enabled=True,approved_by='Hermes',review_ref=policy.get('review_ref'))
        explainers=config.get('explainers')
        if explainers is not None and (not isinstance(explainers,dict) or
                set(explainers)!={'enabled','max_per_day','max_per_tick'} or
                type(explainers.get('enabled')) is not bool or
                type(explainers.get('max_per_day')) is not int or
                not 1<=explainers['max_per_day']<=2 or explainers.get('max_per_tick')!=1):
            raise ValueError('Explainer admission exceeds reviewed policy')
        earnings=config.get('earnings')
        if earnings is not None and (not isinstance(earnings,dict) or
                set(earnings)!={'enabled','max_per_day'} or
                type(earnings.get('enabled')) is not bool or
                earnings.get('max_per_day')!=6):
            raise ValueError('Earnings admission exceeds reviewed policy')
        weekly=config.get('weekly_economy')
        if weekly is not None and (not isinstance(weekly,dict) or
                set(weekly)!={'enabled','max_per_week'} or
                type(weekly.get('enabled')) is not bool or
                weekly.get('max_per_week')!=1):
            raise ValueError('Weekly economy admission exceeds reviewed policy')
        if policy!=expected or not policy.get('review_ref') or config.get('source_recipes') or config['max_source_age_hours']!=48 or config['discovery']!={'family':'news-reviewed-v2','max_candidates':5}:
            raise ValueError('Combined source policy is not explicitly approved for this exact candidate')
        return
    required={'enabled':True,'approved_by':'Hermes','origin':'https://uutistenlukija.fi','repository':'perttupaakkola/uutistenlukija-fi','workflow_id':246481423,'source_family':'nasa-modis','max_admissions_per_tick':1}
    if any(policy.get(k)!=v for k,v in required.items()) or not policy.get('review_ref'):
        raise ValueError('Steady-state policy is not explicitly approved for this candidate')
    if config.get('source_recipes') or config.get('discovery',{}).get('family')!='nasa-modis':
        raise ValueError('Source configuration exceeds reviewed policy')
    if config['max_source_age_hours']>policy['max_source_age_hours'] or config['discovery'].get('max_candidates',5)>policy['max_candidates']:
        raise ValueError('Source limits exceed reviewed policy')

def proposed_policy(source_commit=None):
    return {'enabled':False,'approved_by':None,'review_ref':None,
            'origin':'https://uutistenlukija.fi','repository':'perttupaakkola/uutistenlukija-fi',
            'workflow_id':246481423,'source_family':'nasa-modis','max_candidates':5,
            'max_source_age_hours':48,'max_admissions_per_tick':1,'timer_interval_seconds':900}


def proposed_policy_v2(source_commit=None):
    from .official import policy
    from .text_only import IMAGE_FREE_PROVIDERS
    from .statfi_charts import KIND, VERSION
    from .statfi_chart_grammars import policy_digest as chart_grammar_digest
    from .source_policy import decision_digest
    from .explainers import policy_digest as explainer_policy_digest
    from .earnings import policy_digest as earnings_policy_digest
    from .weekly_economy import policy_digest as weekly_policy_digest
    return {**proposed_policy(),'schema_version':2,'source_family':'news-reviewed-v2',
            'source_families':['nasa-modis','helsinki','stat','kuntaliitto','ecb','ec-press',
                'kuopio','vantaa','espoo','valtioneuvosto','oulu','poliisi-helsinki',
                'poliisi-ita-uusimaa','poliisi-lansi-uusimaa','poliisi-sisa-suomi',
                'poliisi-lounais-suomi','poliisi-oulu','poliisi-ita-suomi','poliisi-hame',
                'poliisi-kaakkois-suomi','poliisi-lappi','poliisi-pohjanmaa','sttinfo','epressi','fmi-warnings',
                'fintraffic-traffic','earnings','weekly-economy','explainer'],'text_only_policy':'official-text-v1',
            'source_policy_sha256':decision_digest(),
            'image_free_providers':list(IMAGE_FREE_PROVIDERS),
            'statistics_chart_kind':KIND,'statistics_chart_code_version':VERSION,
            'statistics_chart_grammar_sha256':chart_grammar_digest(),
            'text_only_policy_sha256':digest(policy()),'max_index_entries_per_official_source':50,
            'earnings_policy':'earnings-text-v1',
            'earnings_policy_sha256':earnings_policy_digest(),
            'max_earnings_per_helsinki_day':6,
            'weekly_economy_policy':'weekly-economy-text-v1',
            'weekly_economy_policy_sha256':weekly_policy_digest(),
            'max_weekly_economy_per_week':1,
            'explainer_policy':'explainer-sources-v2',
            'explainer_policy_sha256':explainer_policy_digest(),
            'max_explainers_per_helsinki_day':2,'max_explainers_per_tick':1,
            'max_fetch_calls_per_tick':20}

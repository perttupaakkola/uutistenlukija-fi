"""Release health decisions. Editorial refusals and isolated outages are notes."""
import json
import re

# Every literal status in live/controller/publish, plus store-driven job statuses.
ACCEPT = {'idle', 'deployed', 'rendered', 'approved', 'rejected', 'stale_retired', 'stale_at_publish',
          'preparation_continues', 'dispatch_retry', 'ref_update_retry', 'dispatched',
          'deploying', 'awaiting_dispatch_visibility', 'image_pending', 'model_unavailable',
          'review_input_changed', 'ready', 'running', 'preparing', 'prepared', 'backfill_prepared'}
# A checkpoint result is a complete healthy scheduler tick even when its story
# still waits for an outside service. Busy alone proves no code ran this tick.
WAIT = {'busy'}
CHECKPOINTS = ACCEPT - {'idle', 'deployed', 'rendered', 'approved', 'rejected', 'stale_retired', 'stale_at_publish'}
WRAPPERS = {'site_refresh_reconcile', 'junavahti_refresh', 'current_facts_refresh'}
REFUSE = {'failed', 'stopped', 'publication_blocked', 'site_refresh_blocked',
          'site_refresh_error', 'policy_changed_before_publication', 'invalid_tick_output'}
BUG = re.compile(r'\b(?P<kind>ImportError|ModuleNotFoundError|AttributeError|KeyError|TypeError|NameError|SyntaxError)\s*:')
POLICY = re.compile(r'(?:policy|authorization).*(?:refus|not .*approv|mismatch|changed|missing)|'
                    r'(?:missing exact|not explicitly approved|unauthori[sz]ed).*policy', re.I)


# Cloudflare serves a mix of old and new files for up to a minute after a deploy.
SETTLING = re.compile(r'^ValueError: Live (?:(?:current facts differ|warning/header asset differs|Junavahti differs) from release'
                      r'|stylesheet differs from site refresh bundle)')


def settling(receipt):
    """True when a round only compared the site while the edge was still changing over (29 Dec 2026: a good
    release was undone 8 seconds after its deploy; the same check passed 29 seconds later)."""
    result = receipt.get('result') if isinstance(receipt, dict) else None
    while isinstance(result, dict) and result.get('status') in WRAPPERS:
        result = result.get('result')
    return (isinstance(result, dict) and result.get('status') == 'site_refresh_error'
            and bool(SETTLING.match(str(result.get('error')))))


def tick_ok(receipt, baseline=None):
    if not isinstance(receipt, dict) or type(receipt.get('exit_code')) is not int:
        raise RuntimeError('invalid publisher receipt')
    if receipt['exit_code'] != 0:
        raise RuntimeError('publisher tick exited ' + str(receipt['exit_code']))
    if receipt.get('code_error'):
        raise RuntimeError('publisher stored code/policy failure: ' + str(receipt['code_error']))
    notes = []
    def validate(result):
        if not isinstance(result, dict) or not isinstance(result.get('status'), str):
            raise RuntimeError('invalid publisher output')
        status = result['status']
        if status not in ACCEPT | WAIT | WRAPPERS | REFUSE:
            raise RuntimeError('unknown publisher status: ' + status)
        if result.get('error') or status in REFUSE:
            raise RuntimeError('publisher tick failed health gate: ' + json.dumps(result))
        # Inspect returned reasons too: caught own-code exceptions must not look transient.
        detail = str(result.get('reason') or '')
        if BUG.search(detail) or POLICY.search(detail):
            raise RuntimeError('publisher code/policy failure: ' + detail)
        errors = result.get('source_errors', [])
        if not isinstance(errors, list) or any(not isinstance(e, dict) for e in errors):
            raise RuntimeError('invalid source_errors output')
        for error in errors:
            message = str(error.get('error', ''))
            if BUG.search(message) or POLICY.search(message):
                raise RuntimeError('publisher code/policy failure: ' + message)
        notes.extend(errors)
        if status in CHECKPOINTS:
            notes.append({'status': status, 'reason': result.get('reason') or 'normal resumable checkpoint'})
        health = result.get('source_health', {})
        if not isinstance(health, dict) or any(type(v) is not bool for v in health.values()):
            raise RuntimeError('invalid source_health output')
        working = {k for k, v in (baseline or {}).items() if v is True}
        if health and working.intersection(health) and not any(health.values()):
            raise RuntimeError('all previously working sources failed after switch')
        if status in WRAPPERS:
            return validate(result.get('result'))
        return 'wait' if status in WAIT else 'accept'
    decision = validate(receipt.get('result'))
    return {'decision': decision, 'notes': notes}


def working_sources(state):
    """Real pre-switch evidence for the first released tick: recent deployed intake.

    Old publisher output has no health telemetry. A deployed, non-fixture packet
    proves its provider answered before the switch. Known current outages are
    excluded. Later runner receipts add direct successful-discovery evidence.
    """
    from pathlib import Path
    import sqlite3
    state = Path(state)
    result = {}
    with sqlite3.connect(f'file:{state / "jobs.sqlite"}?mode=ro', uri=True) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        columns = {r[1] for r in db.execute('PRAGMA table_info(jobs)')}
        if 'publications' not in tables or not {'id', 'packet', 'created_at'} <= columns:
            return result
        for packet, in db.execute("SELECT j.packet FROM jobs j JOIN publications p ON p.job_id=j.id "
                                  "WHERE p.status='deployed' AND julianday(j.created_at)>=julianday('now','-48 hours')"):
            value = json.loads(packet)
            if value.get('fixture') is not False:
                continue
            provider = value.get('publication_basis', {}).get('provider')
            if not provider and any('modis.gsfc.nasa.gov/' in s.get('url', '') for s in value.get('sources', [])):
                provider = 'nasa-modis'
            if provider:
                result[provider] = True
    outages = state / 'source-outages.json'
    if outages.exists():
        for provider in json.loads(outages.read_text()):
            result.pop(provider, None)
    return result


def stored_code_error(state, result):
    """The live scheduler can return ready after controller catches an exception.

    Inspect its persisted error without copying that diagnostic into stdout or
    receipts. Only an exception class/policy-refusal marker leaves this function.
    """
    from pathlib import Path
    import sqlite3
    while isinstance(result, dict) and isinstance(result.get('result'), dict):
        result = result['result']
    if not isinstance(result, dict):
        return None
    job_id = result.get('job_id', result.get('id'))
    if not job_id:
        return None
    try:
        with sqlite3.connect(f'file:{Path(state) / "jobs.sqlite"}?mode=ro', uri=True) as db:
            row = db.execute('SELECT error FROM jobs WHERE id=?', (job_id,)).fetchone()
    except sqlite3.Error:
        return 'diagnostic_read_failed'
    error = str(row[0] or '') if row else ''
    match = BUG.search(error)
    if match:
        return match['kind']
    if POLICY.search(error):
        return 'policy_refusal'
    return None

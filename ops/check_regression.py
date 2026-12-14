"""Compare one complete, uncoloured unittest discovery log, outside the writer lock."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re


BASELINE = Path(__file__).with_name('regression_baseline.json')
HEADER = re.compile(r'^(ERROR|FAIL): (\w+) \((test_\w+\.\w+\.(\w+))\)((?: \(.*\))?)$')
PYTHON = 'env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B -m unittest'


def reference():
    data = json.loads(BASELINE.read_text(encoding='utf-8'))
    cases = {}
    for group in data['groups']:
        for name in group['tests']:
            key = group['outcome'], name
            if key in cases or not group['owner'].strip() or not group['symptom'].strip():
                raise ValueError(f'Invalid baseline entry {key}')
            cases[key] = group
    if Counter(kind for kind, _ in cases) != {'FAIL': 15, 'ERROR': 14}:
        raise ValueError('Expected exactly 15 known failures and 14 known errors')
    return data['tests_run'], cases


def reproduce(name):
    selector = name.split(' ', 1)[0]
    module = selector.split('.')[0]
    # Discovery puts tests/ on sys.path for the suite's sibling imports.
    return f'{PYTHON} discover -s tests -p {module}.py -k {selector}'


def symptom(line):
    # Set iteration order, build hashes and generated page bytes vary between runs.
    if line.startswith("AssertionError: 'margin' not found in {"):
        return re.sub(r'\{[^{}]+\}', 'READABLE_PROPERTIES', line, count=1)
    if line.startswith("AssertionError: '<!doctype html>") and "</html>' == '<!doctype html>" in line:
        return 'AssertionError: HTML == HTML after replacement'
    return re.sub(r" not found in '<!doctype html>.*$", " not found in HTML", line)


def check(log, *, minimum=0):
    floor, cases = reference()
    lines = log.splitlines()
    runs = [i for i, line in enumerate(lines) if line.startswith('Ran ')]
    results = [i for i, line in enumerate(lines) if line.startswith(('FAILED', 'OK'))]
    if len(runs) != 1 or len(results) != 1 or runs[0] >= results[0]:
        raise ValueError('Supply one complete unittest run')
    total = re.fullmatch(r'Ran (\d+) tests in [\d.]+s', lines[runs[0]])
    if not total or int(total[1]) < max(minimum, floor):
        raise ValueError('Missing or reduced test count')
    if lines[results[0]] != 'FAILED (failures=15, errors=14)':
        raise ValueError('Unexpected unittest summary')
    headers = [i for i, line in enumerate(lines) if line.startswith(('ERROR:', 'FAIL:'))]
    actual = Counter()
    for i, end in zip(headers, headers[1:] + runs):
        match = HEADER.fullmatch(lines[i])
        if not match or match[2] != match[4] or i >= runs[0]:
            raise ValueError('Unrecognized test header')
        key = match[1], match[3] + match[5]
        actual[key] += 1
        expected = cases.get(key)
        if expected:
            block = lines[i+1:end]
            exceptions = [s for s in block if re.match(r'^\w+(?:Error|Exception):', s)]
            if (not exceptions or symptom(exceptions[-1]) != expected['symptom']
                    or not any(expected.get('assertion', '') in s for s in block)
                    or 'Traceback (most recent call last):' not in block):
                raise ValueError(f'Changed symptom for {key[1]} ({expected["owner"]})')
    wanted = Counter(cases.keys())
    if actual != wanted:
        raise ValueError(f'Unexpected {dict(actual-wanted)} / missing {dict(wanted-actual)}')
    return int(total[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('log', type=Path, nargs='?')
    source.add_argument('--list', action='store_true', help='show owner, symptom and reproduction per subtest')
    parser.add_argument('--minimum', type=int, default=0, help='require at least this many tests including new ones')
    args = parser.parse_args()
    if args.list:
        for (kind, name), group in reference()[1].items():
            print(f"{kind} {name} | {group['owner']} | {group['symptom']} | {reproduce(name)}")
    else:
        try:
            count = check(args.log.read_text(encoding='utf-8'), minimum=args.minimum)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        print(f'{count} tests, exact baseline matched (15 failures, 14 errors)')


if __name__ == '__main__':
    main()

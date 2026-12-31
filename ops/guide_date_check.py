"""Semantic date checks shared by the all-guide clock sweep and mutation proofs.

Calendar rows explicitly naming an edition are reference data. Relative dated
promises and live deadlines require a declared expiry even before they expire.
Read the rendered output, including metadata/JSON-LD, rather than a slug allowlist.
"""
from functools import lru_cache
from html.parser import HTMLParser
import json
import re

from ops.reader_check import date_findings, dates_in, timed_dates_in
from news_mvp.guide_dates import EVENT_ENDS, declared_facts


class Copy(HTMLParser):
    BLOCKS = {'p', 'li', 'h1', 'h2', 'h3', 'caption', 'tr', 'summary'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.stack, self.script = [], [], None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in self.BLOCKS:
            self.stack.append([tag, []])
        if tag == 'meta' and attrs.get('name') == 'description':
            self.rows.append(attrs.get('content', ''))
        if tag == 'script' and attrs.get('type') == 'application/ld+json':
            self.script = []

    def handle_data(self, text):
        if self.script is not None:
            self.script.append(text)
        else:
            for _, pieces in self.stack:
                pieces.append(text)

    def handle_endtag(self, tag):
        if tag == 'script' and self.script is not None:
            self.schema(json.loads(''.join(self.script)))
            self.script = None
        if tag in self.BLOCKS:
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i][0] == tag:
                    _, pieces = self.stack.pop(i)
                    self.rows.append(''.join(pieces))
                    break

    def schema(self, value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {'text', 'description', 'name'} and isinstance(item, str):
                    self.rows.append(item)
                elif isinstance(item, (dict, list)):
                    self.schema(item)
        elif isinstance(value, list):
            for item in value:
                self.schema(item)


def plain(value):
    return ' '.join(re.sub('<[^>]+>', '', value).split()).replace('\xad', '')


@lru_cache(maxsize=64)
def copy_rows(markup):
    copy = Copy()
    copy.feed(markup)
    return tuple(dict.fromkeys(copy.rows))


# A sentence in the present or future tense about a day that has passed is wrong however it is worded.
PRESENT = re.compile(
    r'\b(?:on|ovat|alkaa|alkavat|päättyy|päättyvät|avataan|avautuu|avautuvat|järjestetään|pidetään|maksetaan|'
    r'vietetään|jatkuu|jatkuvat|tulee|tulevat|saapuu|saapuvat|osuu|osuvat|täyttää|nousee|nousevat|laskee|laskevat|'
    r'lauletaan|siirtyy|siirtyvät|siirtää|äänestetään|julkaistaan|lähetetään|toimitetaan|voi|voit|kannattaa|ehtii|ehtivät)\b', re.I)
# "on tarkistettu 5.1.2027", "ovat päättyneet": already the past.
DONE = re.compile(r'\b(?:on|ovat|ei ole|eivät ole)\b(?:\s+[^\s.;]+){0,7}?\s+\w+(?:tu|ty|dut|dyt|tut|tyt|nut|nyt|neet)\b', re.I)
NEAR = re.compile(r'\b(?:ensi (?:viiko|kuu|vuo|yö|vuode)\w*|tällä viikolla|tässä kuussa|tänä (?:talvena|keväänä|kesänä|syksynä|jouluna)|'
                  r'lähipäivinä|parhaillaan)\b', re.I)

CLAUSE = re.compile(r'[,;]\s|\sja\s(?=[A-ZÅÄÖ])')


def sentences(text):
    return re.split(r'(?<=[.!?])\s+(?=[A-ZÅÄÖ])', text)


def day(value):
    return (value if hasattr(value, 'date') else value[-1]).date()


def stale_present(text, now):
    """Sentences that still speak of a passed day as now or coming. Source notes in parentheses do not count."""
    for sentence in sentences(re.sub(r'\([^()]*\)', '', text)):
        if re.search(r'\d{4} (?:alkaen|lähtien)\b', sentence):
            continue  # A rule in force since that day.
        days = [day(value) for value in dates_in(sentence)]
        if sentence.endswith('?'):
            continue  # A question promises nothing; its answer is checked.
        if not days:
            continue
        if max(days) >= now.date():
            # "Loppiainen on 6.1.2027, ja koulut alkavat 11.1.2027": two statements, and the first can be over alone.
            # A bare list of dates after one verb stays one statement.
            clauses = [clause for clause in CLAUSE.split(sentence) if dates_in(clause) and PRESENT.search(DONE.sub('', clause))]
            if len(clauses) > 1 and any(max(day(value) for value in dates_in(clause)) < now.date() for clause in clauses):
                yield sentence
            continue
        # Judge the clause that carries the date: "tehtiin 1.1.2027, vaikka jäädytys jatkuu" is true.
        # Clauses that report something done ("on tarkistettu") keep their own tense.
        for clause in CLAUSE.split(sentence):
            if dates_in(clause) and PRESENT.search(DONE.sub('', clause)):
                yield sentence
                break


# Unambiguous announcements. General verbs ("on", "voi") are left to reviewers in body copy, where programme
# rows and reference sentences use them truthfully about any year.
PROMISE = re.compile(r'\b(?:alkaa|alkavat|päättyy|avataan|avautuu|avautuvat|järjestetään|maksetaan|jatkuu|tulee|tulevat|'
                     r'julkaistaan|voi (?:tilata|hakea|ilmoittautua|varata)|on (?:auki|avoinna)|ovat (?:auki|avoinna))\b', re.I)


def reference_guide(guide):
    """Guides without an end date or event list: no "ended" notice ever protects their body copy."""
    return guide['path'].strip('/').split('/')[-1] not in EVENT_ENDS and not guide.get('events')


def first_seen(guide):
    """What a reader or a search result shows before the "ended" notice is seen."""
    return [plain(guide.get(key) or '') for key in ('title', 'answer', 'description')]


def check(markup, guide, now):
    facts = declared_facts(guide)
    covered = [plain(fact.at(now)) for fact in facts]
    result = []
    lead = first_seen(guide)
    shown = lead + ([] if guide.get('past_notice') else [plain(raw) for raw in copy_rows(markup)])
    for text in dict.fromkeys(shown):
        result.extend(dict(rule='stale-present', text=sentence) for sentence in stale_present(text, now)
                      if text in lead or (reference_guide(guide) and PROMISE.search(sentence)))
        for sentence in sentences(text):
            if NEAR.search(sentence) and not any(value and value in sentence for value in covered):
                result.append(dict(rule='undeclared-dated-promise', text=sentence))
    for raw in copy_rows(markup):
        text = plain(raw)
        if not re.search(r'\b(?:seuraava(?:t)?|next|tuleva(?:t)?|tänään|today|huomenna|tomorrow|tänä vuonna|voimassa|suljettu|päättyy|ends?)\b', text, re.I):
            continue
        row = dict(text=text, selector='guide-copy', box={}, component='guide-copy')
        result.extend(date_findings([row], now))
        # A question about "next" is not itself a promise. Conditional payment
        # rules without an absolute date and quoted greetings are also not claims
        # about the current calendar. A new dated assertion gets no slug waiver.
        for sentence in re.split(r'(?<=[.!?])\s+(?=[A-ZÅÄÖ])', text):
            relative = re.search(r'\b(?:seuraava(?:t)?|tuleva(?:t)?|tänään|huomenna|tänä vuonna)\b', sentence, re.I)
            deadline = re.search(r'\bpäättyy\b|\bvoimassa\b.*\b(?:asti|saakka)\b', sentence, re.I)
            if not (relative or deadline) or '?' in sentence:
                continue
            if deadline and re.search(r'; sen jälkeen .*arkisto', sentence, re.I):
                # Explicit instructions about the archived edition remain true.
                continue
            assertion = re.split(r'(?<=[.!?])\s+(?=[A-ZÅÄÖ(])', sentence[(relative or deadline).start():], maxsplit=1)[0]
            if not (dates_in(assertion) or timed_dates_in(assertion)):
                continue
            if not any(value and (value in text or sentence in value) for value in covered):
                result.append(dict(rule='undeclared-dated-promise', text=sentence))
    return result

"""Read the authored stylesheet through its real compiler for declaration tests."""
from pathlib import Path
from fractions import Fraction
import re
from news_mvp import styles
ROOT=Path(__file__).resolve().parents[1]


def fixed_colours(value):
    """Fixed hex/RGB colours as exact RGBA values, ignoring strings and URLs."""
    value=re.sub(r'url\([^)]*\)', '', value, flags=re.I)
    value=re.sub(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' ''', '', value, flags=re.X)
    for match in re.finditer(r'#[\da-fA-F]{3,8}\b|\brgba?\([^()]*\)',value,re.I):
        raw=match[0]
        if raw.startswith('#'):
            digits=raw[1:]
            if len(digits) in (3,4):digits=''.join(c*2 for c in digits)
            if len(digits) not in (6,8):continue
            key=tuple(Fraction(int(digits[i:i+2],16)) for i in (0,2,4))+(Fraction(int(digits[6:],16),255) if len(digits)==8 else Fraction(1),)
        else:
            parts=[p.strip() for p in raw[raw.index('(')+1:-1].split(',')]
            if len(parts) not in (3,4):continue
            try:
                alpha=parts[3] if len(parts)==4 else '1'
                key=tuple(Fraction(p[:-1])*255/100 if p.endswith('%') else Fraction(p) for p in parts[:3])+(Fraction(alpha[:-1])/100 if alpha.endswith('%') else Fraction(alpha),)
            except (ValueError,IndexError):continue
        yield key,raw


def css(section=None):
    source=ROOT/'static'
    constants={}
    for rule in styles.rules((source/styles.SOURCES[0]).read_text()):
        if rule.selector==':root' and not rule.context:
            for name,value in styles.declarations(rule.body):
                if name.startswith(('--space-','--type-','--paint-')) or name in ('--listing-max-width','--surface-white','--ink-primary','--ink-slate','--action-navy','--ink-strong','--ink-text','--ink-muted','--link-on-dark','--legacy-dark-ink','--line-light','--surface-dark','--ink-on-dark'):
                    constants[name]=value
    if section:
        name=styles.SOURCES[styles.SECTIONS.index(section)]
        result=styles._compile(((source/name).read_bytes(),)).decode()
    else:result=styles.build(source).decode()
    for name,value in constants.items():result=result.replace('var('+name+')',value)
    return result

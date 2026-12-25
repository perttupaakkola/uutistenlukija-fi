"""Stylesheet ownership and build boundaries, including deliberate faults."""
from pathlib import Path
import tempfile
import unittest
from news_mvp import styles
from style_support import fixed_colours


class StylesheetStructure(unittest.TestCase):
    def test_scanner_keeps_nested_conditions_strings_and_selector_lists(self):
        rules=list(styles.rules('@media print { .a:is(.b,.c)::before {content:"a;{b}";color:red} }'))
        self.assertEqual(len(rules),1)
        self.assertEqual(rules[0].context,('@media print',))
        self.assertEqual(styles.split(rules[0].selector),['.a:is(.b,.c)::before'])
        self.assertEqual(list(styles.declarations(rules[0].body)),[('content','"a;{b}"'),('color','red')])

    def test_invalid_or_file_scoped_directives_refuse(self):
        for css in ('@import "other.css";', '.a{color:red', '.a{color:"red}'):
            with self.subTest(css=css),self.assertRaises(ValueError):list(styles.rules(css))

    def test_comment_like_strings_are_not_removed_from_selectors_or_content(self):
        rule,=styles.rules('.label[data-note="/*literal*/"] {content:"/*literal*/"; /* note */ color:white}')
        self.assertIn('"/*literal*/"',rule.selector)
        self.assertEqual(list(styles.declarations(rule.body)),[('content','"/*literal*/"'),('color','white')])

    def test_repeated_fixed_colours_use_tokens_including_decimal_aliases(self):
        self.assertEqual(next(fixed_colours('rgba(0,0,0,.08)'))[0],next(fixed_colours('rgba(0, 0, 0, 0.08)'))[0])
        self.assertEqual(next(fixed_colours('#abc'))[0],next(fixed_colours('#aabbcc'))[0])
        self.assertEqual(next(fixed_colours('rgb(0,0,0)'))[0],next(fixed_colours('#000'))[0])
        self.assertEqual(list(fixed_colours('content:"#fff";background:url(#fff)')),[])
        root=Path(__file__).resolve().parents[1]/'static';seen={};duplicates=[]
        for name in styles.SOURCES:
            for rule in styles.rules((root/name).read_text()):
                parts=list(styles.rules(rule.body)) if rule.selector.startswith('@keyframes') else [rule]
                for part in parts:
                    for prop,value in styles.declarations(part.body):
                        for colour,literal in fixed_colours(value):
                            # The unchanged white guard requires these literal roots.
                            if prop in ('--bg','--portal-bg') and colour==(255,255,255,1):continue
                            location=f'{name} {part.selector} {prop}:{literal}'
                            if colour in seen:duplicates.append((seen[colour],location))
                            else:seen[colour]=location
        self.assertEqual(duplicates,[],"Put repeated fixed colours in the shared palette")

    def test_ownership_detects_wrong_section_duplicate_and_unexplained_important(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            for name in styles.SOURCES:
                p=root/name;p.parent.mkdir(exist_ok=True);p.write_text('')
            (root/styles.SOURCES[2]).write_text('.main-nav a{color:navy}')
            self.assertEqual(styles.validate(root),[])
            (root/styles.SOURCES[4]).write_text('.main-nav a{color:red!important}')
            errors=styles.validate(root)
            for failure in ('wrong section','duplicate component','unexplained !important'):
                self.assertTrue(any(failure in e for e in errors),errors)
            (root/'stray.css').write_text('body{background:grey}')
            self.assertTrue(any('Stray' in e for e in styles.validate(root)))

    def test_build_uses_only_declared_order_and_rejects_imports(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            for name in styles.SOURCES:
                path=root/name;path.parent.mkdir(exist_ok=True);path.write_text('')
            (root/styles.SOURCES[0]).write_text(':root{--surface-white:#fff;}')
            (root/styles.SOURCES[1]).write_text('/* document */ body { background:var(--surface-white); }')
            built=styles.build(root)
            self.assertEqual(built,b':root{--surface-white:#fff}\nbody{background:var(--surface-white)}\n')
            self.assertEqual(styles.build(root),built)
            (root/styles.SOURCES[1]).write_text('@import "stray.css";')
            with self.assertRaises(ValueError):styles.build(root)

    def test_actual_sources_have_one_owner_and_explained_priorities(self):
        self.assertEqual(styles.validate(Path(__file__).resolve().parents[1]/'static'),[])

    def test_beforeprint_only_classes_are_outside_print_media(self):
        root=Path(__file__).resolve().parents[1]/'static'
        found=[]
        for name in styles.SOURCES:
            for rule in styles.rules((root/name).read_text()):
                if 'guide-print-omit' in rule.selector or 'guide-print-selected' in rule.selector:
                    found.append(rule)
                    self.assertEqual(rule.context,(),rule.selector)
        self.assertTrue(found)

    def test_equivalent_media_queries_cannot_hide_a_late_fixup(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            for name in styles.SOURCES:
                path=root/name;path.parent.mkdir(exist_ok=True);path.write_text('')
            (root/styles.SOURCES[1]).write_text('@media(max-width:600px){.proof{color:red}} @media (max-width: 600px){.proof{color:blue}}')
            self.assertTrue(any('duplicate declaration' in e for e in styles.validate(root)))
            (root/'STRAY.CSS').write_text('body{background:grey}')
            self.assertTrue(any('Stray' in e for e in styles.validate(root)))
            with self.assertRaises(ValueError):list(styles.declarations('color:red; &:hover {color:blue}'))

"""Sharing exact inline bytes must never conceal a one-page mutation."""
import unittest
from ops import reader_release as planning


class SharedGuideModules(unittest.TestCase):
    def test_exact_shared_code_is_covered_and_changed_copy_gets_its_own_page(self):
        pages=[dict(type='guide',path='/a/'),dict(type='guide',path='/b/')]
        html='<main>Guide</main>'
        shared='<style data-reader-module="guide-layout">table{color:black}</style>'
        before=lambda file:html.encode()
        after=lambda file:(html+shared).encode()
        selected,skipped=planning.representatives(pages,after,pages,before)
        self.assertEqual(len(selected),1)
        self.assertEqual(len(skipped),1)
        def changed(file):
            value=after(file)
            return value.replace(b'color:black',b'color:#bbb') if file=='b/index.html' else value
        selected,_=planning.representatives(pages,changed,pages,before)
        self.assertEqual(len(selected),2)
        # An arbitrary unmarked style retains the existing conservative rule.
        selected,_=planning.representatives(pages,lambda file:(html+shared.replace(' data-reader-module="guide-layout"','')).encode(),pages,before)
        self.assertEqual(len(selected),2)

    def test_scripts_starting_with_a_block_and_conflicting_ids_are_bound(self):
        first='<script data-reader-module="guide-print">{show()}</script>'
        second=first.replace('show()', 'hide()')
        a=planning.implementation(first,lambda file:b'')
        b=planning.implementation(second,lambda file:b'')
        self.assertTrue(planning.module_states((a[1],b[1])))
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            planning.implementation(first+second,lambda file:b'')

import tempfile
import unittest
from pathlib import Path

from news_mvp.__main__ import refuse_edit_folder_release


class OnePublisher(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.state, self.code = self.base / 'state', self.base / 'code'
        self.state.mkdir(), self.code.mkdir()
        self.marker = self.base / 'uutistenlukija-releases' / 'lane-on'
        self.marker.parent.mkdir()

    def test_before_the_switch_the_edit_folder_may_release(self):
        refuse_edit_folder_release(self.state, self.code)

    def test_after_the_switch_the_edit_folder_is_refused(self):
        self.marker.touch()
        with self.assertRaisesRegex(ValueError, 'ship_change.sh'):
            refuse_edit_folder_release(self.state, self.code)

    def test_after_the_switch_a_released_copy_may_release(self):
        self.marker.touch()
        (self.code / '.release.json').write_text('{}')
        refuse_edit_folder_release(self.state, self.code)

    def test_both_release_commands_ask(self):
        source = (Path(__file__).parent.parent / 'news_mvp/__main__.py').read_text()
        self.assertIn('if args.command in RELEASE_COMMANDS:\n', source)
        self.assertEqual(source.count('refuse_edit_folder_release('), 2)


if __name__ == '__main__':
    unittest.main()

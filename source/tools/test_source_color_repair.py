import hashlib
import json
from pathlib import Path
import unittest

from build import check_translation, SOURCE_COLOR_REPAIRS


class SourceColorRepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / 'source/translated_catalog.jsonl'
        with path.open(encoding='utf-8') as stream:
            row = next(r for line in stream if (r := json.loads(line))['asset'] == 'species/indix.species'
                       and r['path'] == '/charCreationTooltip/description')
        cls.source, cls.historical_target = row['source'], row['translation']
        cls.bad, cls.corrected = '^green25^reset;', '^green;25^reset;'
        cls.target = cls.historical_target.replace(cls.bad, cls.corrected)
        assert hashlib.sha256(cls.source.encode('utf-8')).hexdigest() in SOURCE_COLOR_REPAIRS

    def test_exact_source_accepts_corrected_Japanese_color(self):
        self.assertEqual(check_translation(self.source, self.target), [])
        self.assertNotIn(self.bad, self.target)

    def test_CRLF_guard_uses_the_same_pinned_source(self):
        self.assertEqual(check_translation(self.source.replace('\n', '\r\n'), self.target), [])

    def test_changed_english_does_not_inherit_the_exception(self):
        self.assertIn('color_sequence_mismatch', check_translation(self.source + ' changed', self.target))

    def test_other_color_changes_are_rejected(self):
        changed = self.target.replace('^orange;', '^blue;', 1)
        self.assertIn('color_sequence_mismatch', check_translation(self.source, changed))

    def test_changing_25_to_26_is_rejected(self):
        changed = self.target.replace(self.corrected, '^green;26^reset;')
        self.assertIn('source_numeric_value_missing', check_translation(self.source, changed))

    def test_unrelated_short_string_is_not_repaired(self):
        self.assertIn('color_sequence_mismatch', check_translation(self.bad, self.corrected))

    def test_historical_form_can_pass_intermediate_replay(self):
        historical = self.target.replace(self.corrected, self.bad)
        self.assertEqual(check_translation(self.source, historical), [])


if __name__ == '__main__':
    unittest.main()

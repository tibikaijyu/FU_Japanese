import hashlib
import json
from pathlib import Path
import unittest

from build import check_translation, SOURCE_LITERAL_PERCENT_SUFFIXES


class SourcePercentSuffixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / 'source/translated_catalog.jsonl'
        row = next(r for line in path.read_text(encoding='utf-8').splitlines()
                   if (r := json.loads(line))['asset'] == 'species/droden.species'
                   and r['path'] == '/charCreationTooltip/description')
        cls.source = row['source']
        cls.target = row['translation'].replace('%E電気', '%電気')
        assert hashlib.sha256(cls.source.encode('utf-8')).hexdigest() in SOURCE_LITERAL_PERCENT_SUFFIXES

    def test_exact_source_accepts_a_Japanese_attribute_after_percent(self):
        self.assertEqual(check_translation(self.source, self.target), [])

    def test_CRLF_source_uses_the_same_full_passage_pin(self):
        self.assertEqual(check_translation(self.source.replace('\n', '\r\n'), self.target), [])

    def test_modified_source_does_not_inherit_literal_interpretation(self):
        self.assertIn('protected_token_mismatch', check_translation(self.source + ' changed', self.target))

    def test_real_printf_E_and_other_placeholders_stay_protected(self):
        for source, target in [('%E', '%'), ('%s %d', '%s'), ('%Electric', '%電気'), ('%.2E', '%')]:
            with self.subTest(source=source):
                self.assertIn('protected_token_mismatch', check_translation(source, target))

    def test_numeric_magnitude_is_still_required(self):
        changed = self.target.replace('40^reset;', '41^reset;')
        self.assertIn('source_numeric_value_missing', check_translation(self.source, changed))

    def test_unrelated_color_change_is_still_rejected(self):
        self.assertIn('color_sequence_mismatch', check_translation(self.source, self.target.replace('^red;', '^blue;', 1)))

    def test_historical_fake_E_is_accepted_only_for_intermediate_replay(self):
        historical = self.target.replace('%電気', '%E電気').replace('電気-^red;40^reset;%', '電気-^red;40^reset;%E電気')
        self.assertEqual(check_translation(self.source, historical), [])


if __name__ == '__main__':
    unittest.main()

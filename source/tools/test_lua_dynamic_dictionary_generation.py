"""Verify that current catalog corrections reach generated runtime captions."""
import json
from pathlib import Path
import tempfile
import unittest

from lua_localization import build_dictionary_only, dynamic_dictionary


class DynamicDictionaryGenerationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)/'project'
        self.source = self.project/'source'
        self.source.mkdir(parents=True)
        self.aliases = {'labels': {'Gangling': 'stale', 'Essential': '必須'},
                        'bee_subtypes': {'carpenter': 'クマバチ'}}
        (self.source/'lua_dynamic_translations.json').write_text(json.dumps(self.aliases), encoding='utf-8')
        rows = [{'asset':'monsters/statuses.config', 'source':'Gangling', 'translation':'ひょろ長い'},
                {'asset':'other.config', 'source':'Essential', 'translation':'unrelated'}]
        (self.source/'translated_catalog.jsonl').write_text('\n'.join(map(json.dumps, rows)), encoding='utf-8')

    def test_current_status_correction_wins_without_replacing_other_aliases_or_keys(self):
        before = (self.source/'lua_dynamic_translations.json').read_bytes()
        data, count = dynamic_dictionary(self.project)
        self.assertEqual(data['labels'], {'Gangling':'ひょろ長い', 'Essential':'必須'})
        self.assertEqual(data['bee_subtypes'], {'carpenter':'クマバチ'})
        self.assertEqual(count, 1)
        self.assertEqual((self.source/'lua_dynamic_translations.json').read_bytes(), before)

    def test_dictionary_candidate_is_utf8_and_previous_artifacts_are_not_overwritten(self):
        output = Path(self.temp.name)/'candidate'
        report = Path(self.temp.name)/'report.json'
        dest = build_dictionary_only(self.project, output, report)
        self.assertEqual(json.loads(dest.read_bytes())['labels']['Gangling'], 'ひょろ長い')
        snapshot = dest.read_bytes(), report.read_bytes()
        with self.assertRaisesRegex(ValueError, 'fresh dictionary'):
            build_dictionary_only(self.project, output, report)
        self.assertEqual((dest.read_bytes(), report.read_bytes()), snapshot)

    def test_invalid_caption_is_rejected_before_any_output_is_created(self):
        self.aliases['bee_subtypes']['carpenter'] = 42
        (self.source/'lua_dynamic_translations.json').write_text(json.dumps(self.aliases), encoding='utf-8')
        output = Path(self.temp.name)/'candidate'
        report = Path(self.temp.name)/'report.json'
        with self.assertRaisesRegex(ValueError, 'Invalid generated'):
            build_dictionary_only(self.project, output, report)
        self.assertFalse(output.exists())
        self.assertFalse(report.exists())


if __name__ == '__main__':
    unittest.main()

import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from lua_literal_semantic_review import (
    apply_dictionary_reviews, current_translations, load_reviews, plan,
    render_asset, verify_reviewed_code,
)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class LiteralReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project, self.mod = Path(self.temp.name) / 'source', Path(self.temp.name) / 'mod'
        (self.project / 'source').mkdir(parents=True)
        self.mod.mkdir()
        self.asset = 'ui.lua'
        self.raw = b'local key = "Primary:"\nwidget.setText("main", "Primary:")\nlocal count = 17\n'
        self.before = 'local key = "Primary:"\nwidget.setText("main", "通常：")\nlocal count = 17\n'.encode('utf-8')
        self.after = 'local key = "Primary:"\nwidget.setText("main", "メイン：")\nlocal count = 17\n'.encode('utf-8')
        start = self.raw.index(b'"Primary:"', self.raw.index(b'widget'))
        self.record = dict(id='display-id', asset=self.asset, source='Primary:',
                           start=start, end=start + len(b'"Primary:"'), upstream_sha256=digest(self.raw))
        self.data = dict(reviews=[dict(source='Primary:', before='通常：', after='メイン：',
                                      literal_ids=['display-id'])],
                         assets=[dict(asset=self.asset, upstream_sha256=digest(self.raw),
                                      before_sha256=digest(self.before), after_sha256=digest(self.after),
                                      literal_locations=[dict(id='display-id', token_index=2)])])
        self.write('lua_manifest.json', dict(selected=[self.record]))
        self.write('lua_translations.json', {'Primary:': '通常：', 'Other': '他'})
        self.write('lua_literal_semantic_review.json', self.data)
        (self.mod / self.asset).write_bytes(self.before)

    def write(self, name, data):
        (self.project / 'source' / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def test_only_the_display_occurrence_changes_and_the_same_english_control_key_stays(self):
        outputs, references = plan(self.project, self.mod, lambda asset: self.raw)
        self.assertEqual(outputs[self.mod / self.asset], self.after)
        self.assertIn(b'local key = "Primary:"', outputs[self.mod / self.asset])
        self.assertEqual((self.mod / self.asset).read_bytes(), self.before)
        self.assertEqual(references[0]['literal_fields'], 1)
        self.assertEqual(verify_reviewed_code(self.data, self.asset, self.before, self.after), 1)

    def test_native_code_drift_is_rejected_before_any_write(self):
        with self.assertRaisesRegex(ValueError, 'Native Lua input'):
            plan(self.project, self.mod, lambda asset: self.raw + b'\n')
        self.assertEqual((self.mod / self.asset).read_bytes(), self.before)

    def test_current_behavior_changes_are_preserved_by_refusing_to_overwrite_them(self):
        changed = self.before.replace(b'count = 17', b'count = 18')
        (self.mod / self.asset).write_bytes(changed)
        with self.assertRaisesRegex(ValueError, 'outside the reviewed generation'):
            plan(self.project, self.mod, lambda asset: self.raw)
        self.assertEqual((self.mod / self.asset).read_bytes(), changed)

    def test_hash_updates_cannot_authorize_nonliteral_or_unselected_literal_changes(self):
        for malicious in [self.after.replace(b'count = 17', b'count = 18'),
                          self.after.replace(b'local key = "Primary:"', b'local key = "changed"')]:
            data = copy.deepcopy(self.data)
            data['assets'][0]['after_sha256'] = digest(malicious)
            with self.assertRaisesRegex(ValueError, 'Nonliteral|Nonselected'):
                verify_reviewed_code(data, self.asset, self.before, malicious)

    def test_a_new_selected_caller_requires_an_explicit_review(self):
        extra = {**self.record, 'id': 'new-caller', 'asset': 'other.lua'}
        self.write('lua_manifest.json', dict(selected=[self.record, extra]))
        with self.assertRaisesRegex(ValueError, 'every selected occurrence'):
            load_reviews(self.project)

    def test_curated_input_is_corrected_idempotently_without_touching_other_keys(self):
        original = {'Primary:': '通常：', 'Other': '他'}
        result = current_translations(self.project, original)
        self.assertEqual(result, {'Primary:': 'メイン：', 'Other': '他'})
        self.assertEqual(current_translations(self.project, result), result)
        self.assertEqual(original['Primary:'], '通常：')
        with self.assertRaisesRegex(ValueError, 'dictionary changed'):
            apply_dictionary_reviews({'Primary:': 'Unreviewed'}, self.data)

    def test_existing_display_hook_is_retained_and_token_offsets_include_its_require(self):
        raw = self.raw + b'local x = tonumber(config)\n'
        record = {**self.record, 'upstream_sha256': digest(raw)}
        hook = dict(asset=self.asset, upstream_sha256=digest(raw), require_helper=True,
                    replacements=[dict(old='tonumber(config)', new='fujpDisplay.number(tonumber(config))', count=1)])
        output, indexes = render_asset(raw, self.asset, [record], {'Primary:': 'メイン：'}, hook)
        self.assertTrue(output.startswith(b'require "/fujp/lua_display.lua"\n'))
        self.assertIn(b'local x = fujpDisplay.number(tonumber(config))', output)
        self.assertIn(b'local key = "Primary:"', output)
        self.assertEqual(indexes['display-id'], 3)

    def test_banner_hook_can_insert_identical_text_without_confusing_the_reviewed_literal(self):
        hook = dict(asset=self.asset, upstream_sha256=digest(self.raw), require_helper=False,
                    replacements=[dict(old='local key = "Primary:"',
                                       new='local key = "Primary:"\nlocal banner = "メイン："', count=1)])
        output, indexes = render_asset(self.raw, self.asset, [self.record], {'Primary:': 'メイン：'}, hook)
        self.assertEqual(indexes['display-id'], 3)
        self.assertEqual(output.decode('utf-8').count('"メイン："'), 2)
        self.assertIn(b'local key = "Primary:"', output)
        self.assertNotIn(b'__FUJP_REVIEW_LITERAL_', output)

    def test_a_hook_cannot_duplicate_the_review_trace_identity(self):
        hook = dict(asset=self.asset, upstream_sha256=digest(self.raw), require_helper=False,
                    replacements=[dict(old='local count = 17',
                                       new='local count = 17\nlocal banner = "__FUJP_REVIEW_LITERAL_display-id__"', count=1)])
        with self.assertRaisesRegex(ValueError, 'duplicated a reviewed literal'):
            render_asset(self.raw, self.asset, [self.record], {'Primary:': 'メイン：'}, hook)


if __name__ == '__main__':
    unittest.main()

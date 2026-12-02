import json
from pathlib import Path
import tempfile
import unittest

from semantic_overrides import apply, plan


class NativeSourceVariantTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.project, self.mod = root / 'project', root / 'mod'
        (self.project / 'source').mkdir(parents=True)
        self.mod.mkdir()
        self.source = 'A line.\n+10% Run'
        self.target = '一行。\n+10% 移動速度'
        self.write(self.project / 'source/manual_semantic_review.json', {self.source: self.target})
        self.row = dict(id='one', asset='example.config', path='/text', source=self.source,
                        translation='一行。\n+10% 走り', method='machine')
        (self.project / 'source/translated_catalog.jsonl').write_text(json.dumps(self.row) + '\n', encoding='utf-8')
        (self.project / 'source/append_translated_catalog.jsonl').write_text('', encoding='utf-8')
        self.patch_path = self.mod / 'example.config.patch'
        self.original = [[{'op': 'test', 'path': '/text', 'value': self.source},
                          {'op': 'replace', 'path': '/text', 'value': self.row['translation']}]]
        self.write(self.patch_path, self.original)
        self.variant = dict(catalog_id='one', asset='example.config', path='/text',
                            canonical_source=self.source, native_source=self.source.replace('\n', '\r\n'),
                            native_asset_sha256='a' * 64, native_patch_sha256=None)
        self.manifest_path = self.project / 'source/native_source_variants.json'
        self.write_manifest([self.variant])

    def write(self, path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def write_manifest(self, entries):
        self.write(self.manifest_path, {'version': 1, 'entries': entries})

    def test_generates_both_exact_guards_and_repeated_generation_has_no_duplicates(self):
        report = apply(self.project, self.mod)
        patch = json.loads(self.patch_path.read_text(encoding='utf-8'))
        self.assertEqual(patch[0][0], self.original[0][0])
        self.assertEqual(patch[1], [
            {'op': 'test', 'path': '/text', 'value': self.variant['native_source']},
            {'op': 'replace', 'path': '/text', 'value': self.target}])
        self.assertEqual(report['added_native_source_variants'], 1)
        self.assertEqual(apply(self.project, self.mod)['changed_files'], 0)

    def test_new_canonical_translation_updates_the_existing_native_branch(self):
        apply(self.project, self.mod)
        target = '一行です。\n+10% 移動速度'
        self.write(self.project / 'source/manual_semantic_review.json', {self.source: target})
        apply(self.project, self.mod)
        patch = json.loads(self.patch_path.read_text(encoding='utf-8'))
        self.assertEqual([g[1]['value'] for g in patch], [target, target])

    def test_rebuild_restores_variant_from_original_generated_patch(self):
        apply(self.project, self.mod)
        expected = self.patch_path.read_bytes()
        self.write(self.patch_path, self.original)
        apply(self.project, self.mod)
        self.assertEqual(self.patch_path.read_bytes(), expected)

    def assert_plan_rejected_without_writing(self, message):
        paths = [p for root in [self.project, self.mod] for p in root.rglob('*') if p.is_file()]
        before = {p: p.read_bytes() for p in paths}
        with self.assertRaisesRegex(ValueError, message):
            apply(self.project, self.mod)
        self.assertEqual({p: p.read_bytes() for p in paths}, before)

    def test_changed_native_english_is_rejected(self):
        self.write_manifest([{**self.variant, 'native_source': self.variant['native_source'] + ' changed'}])
        self.assert_plan_rejected_without_writing('only by LF/CRLF')

    def test_stale_catalog_identity_is_rejected(self):
        self.write_manifest([{**self.variant, 'catalog_id': 'missing'}])
        self.assert_plan_rejected_without_writing('catalog identity changed')

    def test_missing_pin_is_rejected(self):
        self.write_manifest([{**self.variant, 'native_asset_sha256': ''}])
        self.assert_plan_rejected_without_writing('pinned asset hash')

    def test_duplicate_manifest_entry_is_rejected(self):
        self.write_manifest([self.variant, self.variant])
        self.assert_plan_rejected_without_writing('Duplicate native source variant')

    def test_ambiguous_canonical_guard_is_rejected(self):
        self.write(self.patch_path, self.original + self.original)
        self.assert_plan_rejected_without_writing('exactly one canonical guard')

    def test_ambiguous_native_guard_is_rejected(self):
        apply(self.project, self.mod)
        patch = json.loads(self.patch_path.read_text(encoding='utf-8'))
        self.write(self.patch_path, patch + [patch[-1]])
        self.assert_plan_rejected_without_writing('ambiguous or modified')

    def test_partial_build_leaves_unselected_native_asset_untouched(self):
        before = self.patch_path.read_bytes()
        outputs, report = plan(self.project, self.mod, only_assets={'other.config'})
        self.assertNotIn(self.patch_path, outputs)
        self.assertEqual(self.patch_path.read_bytes(), before)
        self.assertEqual(report['added_native_source_variants'], 0)

    def case_variant(self):
        entry = {**self.variant, 'native_source': self.source.lower(), 'variant_kind': 'letter_case'}
        self.write_manifest([entry])
        return entry

    def test_manifest_overlay_preflights_exact_case_guard_without_writes(self):
        entry = {**self.variant, 'native_source': self.source.lower(), 'variant_kind': 'letter_case'}
        manifest_before, patch_before = self.manifest_path.read_bytes(), self.patch_path.read_bytes()
        outputs, report = plan(self.project, self.mod, overlays={self.manifest_path: json.dumps({'version': 1, 'entries': [entry]})})
        patch = json.loads(outputs[self.patch_path])
        self.assertEqual([g[0]['value'] for g in patch], [self.source, entry['native_source']])
        self.assertEqual(report['added_native_source_variants'], 1)
        self.assertEqual(self.manifest_path.read_bytes(), manifest_before)
        self.assertEqual(self.patch_path.read_bytes(), patch_before)

    def test_invalid_manifest_overlay_is_rejected_without_writes(self):
        entry = {**self.variant, 'native_source': self.source + ' changed', 'variant_kind': 'letter_case'}
        manifest_before, patch_before = self.manifest_path.read_bytes(), self.patch_path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'only in ASCII letter case'):
            plan(self.project, self.mod, overlays={self.manifest_path: json.dumps({'version': 1, 'entries': [entry]})})
        self.assertEqual(self.manifest_path.read_bytes(), manifest_before)
        self.assertEqual(self.patch_path.read_bytes(), patch_before)

    def test_empty_manifest_overlay_reconstructs_pre_variant_output(self):
        entry = self.case_variant()
        outputs, report = plan(self.project, self.mod, overlays={self.manifest_path: json.dumps({'version': 1, 'entries': []})})
        self.assertEqual([g[0]['value'] for g in json.loads(outputs[self.patch_path])], [self.source])
        self.assertEqual(report['added_native_source_variants'], 0)
        self.assertEqual(json.loads(self.manifest_path.read_text(encoding='utf-8'))['entries'], [entry])

    def test_declared_letter_case_gets_a_separate_exact_guard(self):
        entry = self.case_variant()
        report = apply(self.project, self.mod)
        patch = json.loads(self.patch_path.read_text(encoding='utf-8'))
        self.assertEqual(patch[0][0]['value'], self.source)
        self.assertEqual(patch[1][0]['value'], entry['native_source'])
        self.assertEqual(patch[1][1]['value'], self.target)
        self.assertEqual(report['added_native_source_variants'], 1)

    def test_letter_case_target_follows_the_one_common_input(self):
        self.case_variant()
        apply(self.project, self.mod)
        target = '一行です。\n+10% 移動速度'
        self.write(self.project / 'source/manual_semantic_review.json', {self.source: target})
        apply(self.project, self.mod)
        patch = json.loads(self.patch_path.read_text(encoding='utf-8'))
        self.assertEqual([g[1]['value'] for g in patch], [target, target])

    def test_letter_case_rebuild_and_repeat_are_stable(self):
        self.case_variant()
        apply(self.project, self.mod)
        expected = self.patch_path.read_bytes()
        self.assertEqual(apply(self.project, self.mod)['changed_files'], 0)
        self.write(self.patch_path, self.original)
        apply(self.project, self.mod)
        self.assertEqual(self.patch_path.read_bytes(), expected)

    def test_letter_case_does_not_change_the_same_text_at_another_pointer(self):
        entry = self.case_variant()
        original = self.original + [[{'op': 'test', 'path': '/sibling', 'value': entry['native_source']},
                                     {'op': 'replace', 'path': '/sibling', 'value': '既存の訳'}]]
        self.write(self.patch_path, original)
        apply(self.project, self.mod)
        patch = json.loads(self.patch_path.read_text(encoding='utf-8'))
        self.assertEqual(patch[1], original[1])

    def test_letter_case_does_not_change_the_same_text_in_another_selected_asset(self):
        entry = self.case_variant()
        row = {**self.row, 'id': 'two', 'asset': 'other.config', 'path': '/other', 'source': 'Other field.', 'translation': '別の旧訳'}
        path = self.project / 'source/translated_catalog.jsonl'
        path.write_text(json.dumps(self.row) + '\n' + json.dumps(row) + '\n', encoding='utf-8')
        self.write(self.project / 'source/manual_semantic_review.json', {self.source: self.target, 'Other field.': '別の欄。'})
        other = [[{'op': 'test', 'path': '/text', 'value': entry['native_source']},
                  {'op': 'replace', 'path': '/text', 'value': '既存の訳'}],
                 [{'op': 'test', 'path': '/other', 'value': 'Other field.'},
                  {'op': 'replace', 'path': '/other', 'value': '別の旧訳'}]]
        self.write(self.mod / 'other.config.patch', other)
        apply(self.project, self.mod)
        patch = json.loads((self.mod / 'other.config.patch').read_text(encoding='utf-8'))
        self.assertEqual(patch[0], other[0])
        self.assertEqual(patch[1][1]['value'], '別の欄。')

    def test_unlisted_letter_case_is_not_automatically_generated(self):
        self.case_variant()
        apply(self.project, self.mod)
        patch = json.loads(self.patch_path.read_text(encoding='utf-8'))
        guards = [group[0]['value'] for group in patch]
        self.assertEqual(len(guards), 2)
        self.assertNotIn(self.source.swapcase(), guards)

    def test_letter_case_rejects_changed_words_and_numbers(self):
        entry = self.case_variant()
        for value in (entry['native_source'].replace('run', 'jump'), entry['native_source'].replace('10', '11')):
            self.write_manifest([{**entry, 'native_source': value}])
            self.assert_plan_rejected_without_writing('ASCII letter case')

    def test_letter_case_rejects_whitespace_and_line_ending_changes(self):
        entry = self.case_variant()
        for value in (entry['native_source'] + ' ', entry['native_source'].replace('\n', '\r\n')):
            self.write_manifest([{**entry, 'native_source': value}])
            self.assert_plan_rejected_without_writing('ASCII letter case')

    def test_letter_case_rejects_identical_source(self):
        entry = self.case_variant()
        self.write_manifest([{**entry, 'native_source': self.source}])
        self.assert_plan_rejected_without_writing('ASCII letter case')

    def test_unknown_variant_kind_is_rejected(self):
        self.write_manifest([{**self.variant, 'variant_kind': 'fuzzy'}])
        self.assert_plan_rejected_without_writing('Unknown native source variant kind')

    def test_existing_letter_case_guard_control_change_is_rejected(self):
        self.case_variant()
        apply(self.project, self.mod)
        patch = json.loads(self.patch_path.read_text(encoding='utf-8'))
        patch[1][0]['inverse'] = True
        self.write(self.patch_path, patch)
        self.assert_plan_rejected_without_writing('ambiguous or modified')

    def test_letter_case_partial_build_skips_other_asset(self):
        self.case_variant()
        outputs, report = plan(self.project, self.mod, only_assets={'other.config'})
        self.assertFalse(outputs)
        self.assertEqual(report['added_native_source_variants'], 0)


if __name__ == '__main__':
    unittest.main()

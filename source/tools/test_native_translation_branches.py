import copy
import json
from pathlib import Path
import tempfile
import unittest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'JapanesePatchRepair/tools'))

from native_translation_branches import generated_rows, guarded_group
from semantic_overrides import apply, plan
from verify_fu_changes import reviewed_native_additions
from repair import apply_batches


class NativeTranslationBranchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.project, self.mod = root / 'project', root / 'mod'
        (self.project / 'source').mkdir(parents=True)
        self.mod.mkdir()
        self.source = '^cyan;Version 2^reset;\nNew: +20% Run'
        self.native = '^cyan;Version 1^reset;\r\nOld: +10% Run'
        self.target = '^cyan;バージョン 2^reset;\n新仕様：走行速度+20%'
        self.native_target = '^cyan;バージョン 1^reset;\n旧仕様：走行速度+10%'
        self.row = dict(id='one', asset='example.config', path='/text', source=self.source,
                        translation=self.source, method='machine')
        (self.project / 'source/translated_catalog.jsonl').write_text(json.dumps(self.row) + '\n', encoding='utf-8')
        (self.project / 'source/append_translated_catalog.jsonl').write_text('', encoding='utf-8')
        self.write(self.project / 'source/manual_semantic_review.json', {self.source: self.target})
        self.patch_path = self.mod / 'example.config.patch'
        self.original = [[{'op': 'test', 'path': '/text', 'value': self.source},
                          {'op': 'replace', 'path': '/text', 'value': self.source}]]
        self.write(self.patch_path, self.original)
        self.entry = dict(id='native-one', catalog_id='one', asset='example.config', path='/text',
                          canonical_source=self.source, native_source=self.native, translation=self.native_target,
                          review_scope='whole_passage', native_asset_sha256='a' * 64, native_patch_sha256=None)
        self.manifest = self.project / 'source/native_translation_branches.json'
        self.write_manifest([self.entry])

    def write(self, path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def write_manifest(self, entries):
        self.write(self.manifest, dict(version=1, entries=entries))

    def read_patch(self):
        return json.loads(self.patch_path.read_text(encoding='utf-8'))

    def rejected(self, pattern):
        paths = [p for root in (self.project, self.mod) for p in root.rglob('*') if p.is_file()]
        before = {p: p.read_bytes() for p in paths}
        with self.assertRaisesRegex(ValueError, pattern):
            apply(self.project, self.mod)
        self.assertEqual({p: p.read_bytes() for p in paths}, before)

    def test_each_exact_version_selects_its_own_translation(self):
        apply(self.project, self.mod)
        patch = self.read_patch()
        for source, target in ((self.source, self.target), (self.native, self.native_target)):
            result = apply_batches(dict(text=source, sibling='untouched'), patch)
            self.assertEqual(result, dict(text=target, sibling='untouched'))

    def test_unknown_and_undeclared_newline_variant_remain_unchanged(self):
        apply(self.project, self.mod)
        for source in (self.native + ' changed', self.native.replace('\r\n', '\n'), self.native + ' '):
            self.assertEqual(apply_batches(dict(text=source), self.read_patch())['text'], source)

    def test_repeated_generation_and_head_rebuild_match(self):
        report = apply(self.project, self.mod)
        self.assertEqual(report['added_native_translation_branches'], 1)
        expected = self.patch_path.read_bytes()
        self.assertEqual(apply(self.project, self.mod)['changed_files'], 0)
        self.write(self.patch_path, self.original)
        apply(self.project, self.mod)
        self.assertEqual(self.patch_path.read_bytes(), expected)

    def test_branch_target_updates_independently(self):
        apply(self.project, self.mod)
        target = self.native_target.replace('旧仕様', '以前の仕様')
        self.write_manifest([{**self.entry, 'translation': target}])
        report = apply(self.project, self.mod)
        self.assertEqual(report['updated_native_translation_branches'], 1)
        self.assertEqual([g[1]['value'] for g in self.read_patch()], [self.target, target])

    def test_canonical_target_update_does_not_change_native_translation(self):
        apply(self.project, self.mod)
        target = self.target.replace('新仕様', '新しい仕様')
        self.write(self.project / 'source/manual_semantic_review.json', {self.source: target})
        apply(self.project, self.mod)
        self.assertEqual([g[1]['value'] for g in self.read_patch()], [target, self.native_target])

    def test_partial_build_leaves_other_asset_untouched(self):
        before = self.patch_path.read_bytes()
        outputs, report = plan(self.project, self.mod, only_assets={'other.config'})
        self.assertFalse(outputs)
        self.assertEqual(report['added_native_translation_branches'], 0)
        self.assertEqual(self.patch_path.read_bytes(), before)

    def test_stale_catalog_identity_rejected(self):
        self.write_manifest([{**self.entry, 'canonical_source': self.source + ' changed'}])
        self.rejected('catalog identity changed')

    def test_unpinned_asset_or_patch_rejected(self):
        for key, value in (('native_asset_sha256', ''), ('native_patch_sha256', 'bad')):
            self.write_manifest([{**self.entry, key: value}])
            self.rejected('hash')

    def test_unsafe_asset_or_pointer_rejected(self):
        for key, value in (('asset', '../example.config'), ('asset', 'C:/example.config'), ('path', '/bad~2')):
            row = {**self.row, key: value}
            (self.project / 'source/translated_catalog.jsonl').write_text(json.dumps(row) + '\n', encoding='utf-8')
            self.write_manifest([{**self.entry, key: value}])
            self.rejected('Unsafe')

    def test_lf_only_alias_rejected(self):
        self.write_manifest([{**self.entry, 'native_source': self.source.replace('\n', '\r\n')}])
        self.rejected('LF/CRLF-only')

    def test_partial_review_rejected(self):
        self.write_manifest([{**self.entry, 'review_scope': 'specified_lines_only'}])
        self.rejected('full source review')

    def test_duplicate_id_and_source_rejected(self):
        self.write_manifest([self.entry, self.entry])
        self.rejected('Duplicate')
        self.write_manifest([self.entry, {**self.entry, 'id': 'two'}])
        self.rejected('Duplicate')

    def test_translation_numbers_and_colors_validated(self):
        for target in (self.native_target.replace('10', '20'), self.native_target.replace('^cyan;', '^red;')):
            self.write_manifest([{**self.entry, 'translation': target}])
            self.rejected('Invalid native translation branch translation')

    def test_missing_or_duplicate_canonical_guard_rejected(self):
        self.write(self.patch_path, [guarded_group(self.entry)])
        self.rejected('exactly one canonical guard')
        self.write(self.patch_path, self.original + self.original)
        self.rejected('exactly one canonical guard')

    def test_inverse_canonical_guard_rejected(self):
        document = copy.deepcopy(self.original)
        document[0][0]['inverse'] = True
        self.write(self.patch_path, document)
        self.rejected('exactly one canonical guard')

    def test_duplicate_or_modified_native_guard_rejected(self):
        for transform in ('duplicate', 'inverse', 'path'):
            document = self.original + [guarded_group(self.entry)]
            if transform == 'duplicate':
                document.append(guarded_group(self.entry))
            elif transform == 'inverse':
                document[-1][0]['inverse'] = True
            else:
                document[-1][1]['path'] = '/sibling'
            self.write(self.patch_path, document)
            self.rejected('ambiguous or modified')

    def test_inventory_reads_actual_stale_target_and_requires_guard(self):
        apply(self.project, self.mod)
        self.assertTrue(next(generated_rows(self.project, self.mod))['generated_input_matches'])
        document = self.read_patch()
        document[-1][1]['value'] = 'stale'
        self.write(self.patch_path, document)
        record = next(generated_rows(self.project, self.mod))
        self.assertEqual(record['translation'], 'stale')
        self.assertEqual(record['source'], self.native.replace('\r\n', '\n'))
        self.assertFalse(record['generated_input_matches'])
        self.write(self.patch_path, self.original)
        with self.assertRaisesRegex(ValueError, 'Missing'):
            list(generated_rows(self.project, self.mod))

    def test_boundary_gate_rejects_changed_or_missing_declared_tail(self):
        group = guarded_group(self.entry)
        original = copy.deepcopy(self.original)
        self.assertEqual(reviewed_native_additions(original, original + [group], 'example.config', [], [self.entry], {}), original)
        for document in (original, original + [group, group], original + [list(reversed(group))]):
            with self.assertRaisesRegex(ValueError, 'exact manifests'):
                reviewed_native_additions(original, document, 'example.config', [], [self.entry], {})
        changed = copy.deepcopy(group)
        changed[1]['value'] = self.target
        with self.assertRaisesRegex(ValueError, 'exact manifests'):
            reviewed_native_additions(original, original + [changed], 'example.config', [], [self.entry], {})


if __name__ == '__main__':
    unittest.main()

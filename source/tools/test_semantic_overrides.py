import json
from pathlib import Path
import tempfile
import unittest

from semantic_overrides import apply, plan, review_mapping
from apply_semantic_review import plan as review_plan


class SemanticOverrideTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.project, self.mod = root / 'source', root / 'FU_Japanese'
        (self.project / 'source').mkdir(parents=True)
        (self.mod / 'fujp').mkdir(parents=True)
        self.english = 'A line.\n+10% Run'
        self.old = '一行。\n+10% 走り'
        self.new = '一行。\n+10% 移動速度'
        self.write(self.project / 'source/manual_semantic_review.json', {self.english:self.new})
        self.catalog = dict(id='one', asset='example.config', path='/text', source=self.english,
                            translation=self.old, method='machine')
        (self.project / 'source/translated_catalog.jsonl').write_text(json.dumps(self.catalog)+'\n', encoding='utf-8')
        (self.project / 'source/append_translated_catalog.jsonl').write_text('', encoding='utf-8')
        self.patch = [[{'op':'test','path':'/text','value':english},
                       {'op':'replace','path':'/text','value':self.old}]
                      for english in [self.english, self.english.replace('\n','\r\n')]]
        self.write(self.mod / 'example.config.patch', self.patch)
        self.write(self.mod / 'fujp/species_display.config', {'id':'stable', 'entries':[{'source':self.english,'translation':self.old}], 'cost':42})

    def write(self, path, data):
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')

    def test_updates_both_guard_variants_and_runtime_fallback(self):
        report = apply(self.project, self.mod)
        patch = json.loads((self.mod / 'example.config.patch').read_text(encoding='utf-8'))
        for original, updated in zip(self.patch, patch):
            self.assertEqual(original[0], updated[0])
            self.assertEqual(updated[1], {**original[1], 'value':self.new})
        runtime = json.loads((self.mod / 'fujp/species_display.config').read_text(encoding='utf-8'))
        self.assertEqual(runtime, {'id':'stable','entries':[{'source':self.english,'translation':self.new}],'cost':42})
        self.assertEqual(report['changed_operations'], 2)
        self.assertEqual(report['runtime_dictionary_fields'], 1)
        self.assertEqual(apply(self.project, self.mod)['changed_files'], 0)

    def test_reapplies_after_historical_payload_is_restored(self):
        apply(self.project, self.mod)
        self.write(self.mod / 'example.config.patch', self.patch)
        apply(self.project, self.mod)
        patch = json.loads((self.mod / 'example.config.patch').read_text(encoding='utf-8'))
        self.assertEqual([g[1]['value'] for g in patch], [self.new,self.new])

    def test_missing_reviewed_source_fails_before_writing(self):
        self.write(self.mod / 'example.config.patch', [])
        dictionary = (self.mod / 'fujp/species_display.config').read_bytes()
        catalog = (self.project / 'source/translated_catalog.jsonl').read_bytes()
        with self.assertRaises(ValueError):
            apply(self.project, self.mod)
        self.assertEqual((self.mod / 'fujp/species_display.config').read_bytes(), dictionary)
        self.assertEqual((self.project / 'source/translated_catalog.jsonl').read_bytes(), catalog)

    def test_a_shared_source_in_another_asset_cannot_hide_a_missing_field(self):
        other = dict(self.catalog, id='two', asset='other.config')
        path = self.project / 'source/translated_catalog.jsonl'
        path.write_text(''.join(json.dumps(r)+'\n' for r in [self.catalog, other]), encoding='utf-8')
        self.write(self.mod / 'other.config.patch', [])
        before = (self.mod / 'example.config.patch').read_bytes()
        with self.assertRaisesRegex(ValueError, 'every catalog field'):
            apply(self.project, self.mod)
        self.assertEqual((self.mod / 'example.config.patch').read_bytes(), before)

    def test_a_shared_source_at_another_pointer_cannot_hide_a_missing_field(self):
        other = dict(self.catalog, id='two', path='/other')
        path = self.project / 'source/translated_catalog.jsonl'
        path.write_text(''.join(json.dumps(r)+'\n' for r in [self.catalog, other]), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'every catalog field'):
            plan(self.project, self.mod)

    def test_each_generated_pointer_needs_its_own_reviewed_guard(self):
        row = dict(self.catalog, generated_paths=['/text', '/copy'])
        path = self.project / 'source/translated_catalog.jsonl'
        path.write_text(json.dumps(row)+'\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'every catalog field'):
            plan(self.project, self.mod)
        self.write(self.mod / 'example.config.patch', self.patch + [[
            {'op':'test', 'path':'/copy', 'value':self.english},
            {'op':'replace', 'path':'/copy', 'value':self.old}]])
        outputs, report = plan(self.project, self.mod)
        self.assertEqual(report['reviewed_catalog_fields'], 2)
        self.assertEqual(json.loads(outputs[self.mod/'example.config.patch'])[-1][1]['value'], self.new)

    def test_an_inverse_guard_cannot_stand_in_for_the_reviewed_source(self):
        other = dict(self.catalog, id='two', asset='other.config')
        path = self.project / 'source/translated_catalog.jsonl'
        path.write_text(''.join(json.dumps(r)+'\n' for r in [self.catalog, other]), encoding='utf-8')
        self.write(self.mod / 'other.config.patch', [[
            {'op':'test', 'path':'/text', 'value':self.english, 'inverse':True},
            {'op':'replace', 'path':'/text', 'value':self.old}]])
        with self.assertRaisesRegex(ValueError, 'every catalog field'):
            plan(self.project, self.mod)

    def test_shared_sources_and_line_ending_variants_still_cover_distinct_fields(self):
        other = dict(self.catalog, id='two', asset='other.config')
        path = self.project / 'source/translated_catalog.jsonl'
        path.write_text(''.join(json.dumps(r)+'\n' for r in [self.catalog, other]), encoding='utf-8')
        self.write(self.mod / 'other.config.patch', self.patch)
        outputs, report = plan(self.project, self.mod)
        self.assertEqual(report['reviewed_catalog_fields'], 2)
        for asset in ['example.config', 'other.config']:
            self.assertEqual([g[1]['value'] for g in json.loads(outputs[self.mod/(asset+'.patch')])],
                             [self.new, self.new])

    def test_explicit_current_review_outranks_historical_alias(self):
        alternate = self.english + ' '
        self.write(self.project / 'source/manual_semantic_review.json', {self.english:self.new,alternate:self.new+'。'})
        self.write(self.project / 'source/followup_022_manifest.json', {'patch_translations':[{'source':alternate,'canonical_source':self.english}]})
        manual, aliases = review_mapping(self.project)
        self.assertEqual(manual[aliases[alternate]], self.new+'。')

    def multi_version_review(self, second_translation='図鑑'):
        rows = []
        for index, old in enumerate(['コードx', second_translation]):
            asset = 'book' + str(index) + '.config'
            rows.append(dict(id=str(index), asset=asset, path='/text', source='Codex',
                             translation=old, method='machine'))
            self.write(self.mod / (asset + '.patch'), [
                [{'op':'test','path':'/text','value':'Codex'},
                 {'op':'replace','path':'/text','value':old}],
                [{'op':'test','path':'/cost','value':42},
                 {'op':'replace','path':'/cost','value':42}]
            ])
        (self.project / 'source/translated_catalog.jsonl').write_text(
            ''.join(json.dumps(row, ensure_ascii=False)+'\n' for row in rows), encoding='utf-8')
        return dict(source='Codex', before=['コードx', '図鑑'], after='コーデックス',
                    review_scope='whole_passage', rationale='Both uses explicitly reviewed.')

    def test_exact_reviewed_old_versions_converge_and_keep_actual_provenance(self):
        decision = self.multi_version_review()
        outputs, references = review_plan(self.project, self.mod, [decision])
        self.assertEqual([row['before'] for row in references], ['コードx', '図鑑'])
        for index in range(2):
            path = self.mod / ('book' + str(index) + '.config.patch')
            old = json.loads(path.read_text(encoding='utf-8'))
            new = json.loads(outputs[path])
            self.assertEqual(new[0][0], old[0][0])
            self.assertEqual(new[0][1], {**old[0][1], 'value':'コーデックス'})
            self.assertEqual(new[1], old[1])

    def test_unlisted_old_version_fails_without_writing_any_file(self):
        decision = self.multi_version_review('未確認の訳')
        before = {path:path.read_bytes() for path in self.temp_path_files()}
        with self.assertRaisesRegex(ValueError, 'Catalog changed since review'):
            review_plan(self.project, self.mod, [decision])
        self.assertEqual({path:path.read_bytes() for path in before}, before)

    def temp_path_files(self):
        return [path for root in [self.project, self.mod] for path in root.rglob('*') if path.is_file()]

    def scoped_spring_fixture(self):
        self.write(self.project / 'source/manual_semantic_review.json', {'Spring':'春'})
        rows = [dict(id=name, asset=name+'.config', path='/name', source='Spring',
                     translation='春', method='glossary') for name in ['biome', 'jump']]
        (self.project / 'source/translated_catalog.jsonl').write_text(
            ''.join(json.dumps(row, ensure_ascii=False)+'\n' for row in rows), encoding='utf-8')
        for row in rows:
            self.write(self.mod / (row['asset']+'.patch'), [[
                {'op':'test','path':'/name','value':'Spring'},
                {'op':'replace','path':'/name','value':'春'}]])
        entry = dict(catalog='translated_catalog.jsonl', id='jump', asset='jump.config',
                     path='/name', source='Spring', translation='スプリング')
        self.write(self.project / 'source/context_semantic_review.json', [entry])
        return entry

    def test_scoped_word_preserves_other_meaning_and_survives_regeneration(self):
        self.scoped_spring_fixture()
        original = (self.mod / 'jump.config.patch').read_bytes()
        apply(self.project, self.mod)
        read = lambda name: json.loads((self.mod / (name+'.config.patch')).read_text(encoding='utf-8'))
        self.assertEqual(read('biome')[0][1]['value'], '春')
        self.assertEqual(read('jump')[0][0], {'op':'test','path':'/name','value':'Spring'})
        self.assertEqual(read('jump')[0][1]['value'], 'スプリング')
        self.assertEqual(apply(self.project, self.mod)['changed_files'], 0)
        (self.mod / 'jump.config.patch').write_bytes(original)
        apply(self.project, self.mod)
        self.assertEqual(read('jump')[0][1]['value'], 'スプリング')

    def test_partial_regeneration_does_not_require_or_touch_other_asset(self):
        self.scoped_spring_fixture()
        (self.mod / 'biome.config.patch').unlink()
        apply(self.project, self.mod, only_assets={'jump.config'})
        rows = [json.loads(line) for line in (self.project / 'source/translated_catalog.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual(rows[0]['method'], 'glossary')
        self.assertEqual(rows[1]['translation'], 'スプリング')
        self.assertFalse((self.mod / 'biome.config.patch').exists())

    def test_stale_scoped_identity_fails_before_any_write(self):
        entry = self.scoped_spring_fixture()
        self.write(self.project / 'source/context_semantic_review.json', [{**entry, 'path':'/different'}])
        before = {path:path.read_bytes() for path in self.temp_path_files()}
        with self.assertRaisesRegex(ValueError, 'catalog identity changed'):
            apply(self.project, self.mod)
        self.assertEqual({path:path.read_bytes() for path in before}, before)

    def test_global_review_cannot_erase_a_different_scoped_meaning(self):
        self.scoped_spring_fixture()
        with self.assertRaisesRegex(ValueError, 'conflicts with a context-specific'):
            review_plan(self.project, self.mod, [dict(source='Spring', before='春', after='春',
                        review_scope='whole_passage', rationale='This global override would erase the jump meaning.')])

    def test_duplicate_scoped_guard_fails_before_any_write(self):
        self.scoped_spring_fixture()
        path = self.mod / 'jump.config.patch'
        document = json.loads(path.read_text(encoding='utf-8'))
        self.write(path, document + document)
        before = {file:file.read_bytes() for file in self.temp_path_files()}
        with self.assertRaisesRegex(ValueError, 'exactly one guard'):
            apply(self.project, self.mod)
        self.assertEqual({file:file.read_bytes() for file in before}, before)


if __name__ == '__main__':
    unittest.main()

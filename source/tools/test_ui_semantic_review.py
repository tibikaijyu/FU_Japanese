import copy
import json
from pathlib import Path
import tempfile
import unittest

from ui_image_labels import button_group, overlay_group
from ui_semantic_review import plan, reviewed_document


class UiSemanticReviewTests(unittest.TestCase):
    def setUp(self):
        task_dir = Path(__file__).resolve().parents[3] / '.local/translation-audit-20261128'
        self.tmp = tempfile.TemporaryDirectory(prefix='fu-ui-review-', dir=task_dir)
        assert Path(self.tmp.name).resolve().parent == task_dir.resolve()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name) / 'source'
        self.mod = Path(self.tmp.name) / 'mod'
        (self.project / 'source').mkdir(parents=True)
        self.mod.mkdir()
        self.baseline = {'format_version': 1, 'entries': [{
            'id': 'legend', 'kind': 'overlays', 'asset': 'menu.config',
            'widget_root': '/gui', 'guards': {'/gui/background/fileBody': '/menu.png'},
            'labels': [dict(name='fuJapaneseBio', source='BIO FUEL', text='バイオ',
                            rect=[181, 93, 32, 13], fontSize=8),
                       dict(name='fuJapaneseOther', source='OTHER', text='別',
                            rect=[240, 93, 32, 13], fontSize=8)]}]}
        self.review = dict(entry_id='legend', label_name='fuJapaneseBio', asset='menu.config',
                           source='BIO FUEL', before='バイオ', after='バイオ燃料')
        self.patch = [[{'op': 'test', 'path': '/title', 'value': 'Other'},
                       {'op': 'replace', 'path': '/title', 'value': '別'}],
                      overlay_group(self.baseline['entries'][0])]
        self.write(self.project / 'source/ui_image_labels.json', self.baseline)
        self.write(self.project / 'source/ui_semantic_review.json', [self.review])
        self.write(self.mod / 'menu.config.patch', self.patch)

    def write(self, path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def test_apply_replay_and_idempotence_keep_controls(self):
        outputs, report = plan(self.project, self.mod, self.baseline)
        generated = json.loads(outputs[self.mod / 'menu.config.patch'])
        self.assertEqual(generated[0], self.patch[0])
        self.assertEqual(generated[1][0], self.patch[1][0])
        # Independent expected geometry: center (197, 99.5) stays fixed.
        label = next(op['value'] for op in generated[1] if op['path'] == '/gui/fuJapaneseBioTitle')
        self.assertEqual(label['value'], 'バイオ燃料')
        self.assertEqual(label['position'], [197.0, 99.5])
        self.assertEqual(label['fontSize'], 8)
        expected = copy.deepcopy(self.patch)
        next(op['value'] for op in expected[1] if op['path'] == '/gui/fuJapaneseBioTitle')['value'] = 'バイオ燃料'
        self.assertEqual(generated, expected)
        self.assertEqual(generated[1][-2:], self.patch[1][-2:])
        self.assertEqual(report['reviewed_fields'], 1)
        for path, text in outputs.items():
            path.write_text(text, encoding='utf-8')
        self.assertEqual(plan(self.project, self.mod, self.baseline)[0], {})
        self.write(self.mod / 'menu.config.patch', self.patch)
        replay, _ = plan(self.project, self.mod, self.baseline)
        self.assertEqual(json.loads(replay[self.mod / 'menu.config.patch']), generated)

    def test_unreviewed_source_style_change_is_rejected(self):
        current = copy.deepcopy(self.baseline)
        current['entries'][0]['labels'][0]['zlevel'] = 99
        self.write(self.project / 'source/ui_image_labels.json', current)
        with self.assertRaisesRegex(ValueError, 'unreviewed changes'):
            plan(self.project, self.mod, self.baseline)

    def test_changed_image_guard_is_rejected_without_writes(self):
        self.patch[1][0]['value'] = '/different.png'
        self.write(self.mod / 'menu.config.patch', self.patch)
        before = (self.project / 'source/ui_image_labels.json').read_bytes()
        with self.assertRaisesRegex(ValueError, 'guarded UI group'):
            plan(self.project, self.mod, self.baseline)
        self.assertEqual((self.project / 'source/ui_image_labels.json').read_bytes(), before)

    def test_duplicate_review_and_source_mismatch_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            reviewed_document(self.baseline, [self.review, self.review])
        self.review['source'] = 'DIESEL'
        with self.assertRaisesRegex(ValueError, 'English'):
            reviewed_document(self.baseline, [self.review])

    def test_text_review_cannot_authorize_layout_or_controls(self):
        self.review['presentation'] = {'fontSize': dict(before=8, after=6)}
        with self.assertRaisesRegex(ValueError, 'presentation'):
            reviewed_document(self.baseline, [self.review])

    def test_duplicate_overlay_is_rejected(self):
        self.patch.append(copy.deepcopy(self.patch[1]))
        self.write(self.mod / 'menu.config.patch', self.patch)
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            plan(self.project, self.mod, self.baseline)

    def button_fixture(self):
        entry = dict(id='mash', kind='button', asset='menu.config', widget='/gui/toggleCrafting',
                     guards={'/gui/toggleCrafting/type': 'button',
                             '/gui/toggleCrafting/base': '/press.png',
                             '/gui/toggleCrafting/hover': '/pressover.png'},
                     images={'base': '/blank.png', 'hover': '/blankhover.png'},
                     text='圧搾', fontSize=9, source_image_text=['mash'])
        self.baseline['entries'].append(entry)
        self.patch.append(button_group(entry))
        review = dict(entry_id='mash', label_name=None, asset='menu.config', source='mash',
                      before='圧搾', after='すりつぶす')
        self.write(self.project / 'source/ui_image_labels.json', self.baseline)
        self.write(self.project / 'source/ui_semantic_review.json', [self.review, review])
        self.write(self.mod / 'menu.config.patch', self.patch)
        return entry, review

    def test_button_and_overlay_replay_preserve_all_other_operations(self):
        _, _ = self.button_fixture()
        outputs, report = plan(self.project, self.mod, self.baseline)
        generated = json.loads(outputs[self.mod / 'menu.config.patch'])
        expected = copy.deepcopy(self.patch)
        expected[1][2]['value']['value'] = self.review['after']
        # The full guard, image replacements and font operation stay exact.
        expected[2][-2]['value'] = 'すりつぶす'
        self.assertEqual(generated, expected)
        self.assertEqual(report['reviewed_fields'], 2)
        self.assertEqual(report['guarded_groups'], 2)
        for path, text in outputs.items():
            path.write_text(text, encoding='utf-8')
        self.assertEqual(plan(self.project, self.mod, self.baseline)[0], {})
        self.write(self.mod / 'menu.config.patch', self.patch)
        replay, _ = plan(self.project, self.mod, self.baseline)
        self.assertEqual(json.loads(replay[self.mod / 'menu.config.patch']), expected)

    def test_button_guard_or_font_drift_is_rejected_without_writes(self):
        self.button_fixture()
        before = (self.project / 'source/ui_image_labels.json').read_bytes()
        for index in [1, -1]:
            changed = copy.deepcopy(self.patch)
            changed[2][index]['value'] = '/different.png' if index == 1 else 10
            self.write(self.mod / 'menu.config.patch', changed)
            with self.assertRaisesRegex(ValueError, 'guarded UI group'):
                plan(self.project, self.mod, self.baseline)
            self.assertEqual((self.project / 'source/ui_image_labels.json').read_bytes(), before)

    def test_later_button_review_accepts_previously_approved_overlay_text(self):
        self.button_fixture()
        intermediate = copy.deepcopy(self.baseline)
        intermediate['entries'][0]['labels'][0]['text'] = self.review['after']
        self.write(self.project / 'source/ui_image_labels.json', intermediate)
        outputs, _ = plan(self.project, self.mod, self.baseline)
        self.assertEqual(json.loads(outputs[self.project / 'source/ui_image_labels.json'])
                         ['entries'][1]['text'], 'すりつぶす')
        # The same intermediate state cannot authorize an unrelated font edit.
        intermediate['entries'][0]['labels'][0]['fontSize'] = 10
        self.write(self.project / 'source/ui_image_labels.json', intermediate)
        with self.assertRaisesRegex(ValueError, 'unreviewed changes'):
            plan(self.project, self.mod, self.baseline)

    def test_button_unreviewed_image_or_callback_change_is_rejected(self):
        self.button_fixture()
        for field, value in [('images', {'base': '/other.png'}), ('callback', 'changed')]:
            current = copy.deepcopy(self.baseline)
            current['entries'][1][field] = value
            self.write(self.project / 'source/ui_image_labels.json', current)
            with self.assertRaisesRegex(ValueError, 'unreviewed changes'):
                plan(self.project, self.mod, self.baseline)

    def test_button_identity_and_old_text_are_checked(self):
        _, review = self.button_fixture()
        for field, value in [('label_name', 'caption'), ('source', 'PRESS'),
                             ('before', '別の訳'), ('asset', 'other.config')]:
            changed = dict(review, **{field: value})
            with self.assertRaises(ValueError):
                reviewed_document(self.baseline, [changed])
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            reviewed_document(self.baseline, [review, review])

    def test_duplicate_button_group_is_rejected(self):
        self.button_fixture()
        self.patch.append(copy.deepcopy(self.patch[2]))
        self.write(self.mod / 'menu.config.patch', self.patch)
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            plan(self.project, self.mod, self.baseline)


if __name__ == '__main__':
    unittest.main()

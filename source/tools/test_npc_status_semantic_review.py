"""Reject uncontrolled edits around exact NPC display lookup corrections."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from append_localization import npc_override
from npc_status_semantic_review import (
    load_reviews, sha, verify_reviewed_code, verify_native_regeneration,
    verify_canonical_delta, curated_mapping,
)


class NpcStatusReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        (self.project / 'source').mkdir()
        (self.project / 'tools').mkdir()
        self.native = b'function status()\r\n\tnpc.setStatusText(storage.statusText)\r\nend\r\n'
        self.old = {'Running their mouth': '口からでまかせを言っている', 'Is representing': '代表しているつもりだ', 'Unchanged': '維持'}
        self.new = {**self.old, 'Running their mouth': 'しゃべりまくっている', 'Is representing': '代表している'}
        self.before = npc_override(self.native.decode().replace('\r\n', '\n'), self.old).encode()
        self.after = npc_override(self.native.decode().replace('\r\n', '\n'), self.new).encode()
        self.old_manual = json.dumps({**self.old, 'Other': '別'}, ensure_ascii=False)
        self.new_manual = json.dumps({**self.new, 'Other': '別'}, ensure_ascii=False)
        def generator(mapping):
            return "STATUS = '''" + '\n'.join(s+'\t'+t for s,t in mapping.items()) + "'''\nOTHER = {'Other': '別'}\n"
        self.old_gen, self.new_gen = generator(self.old), generator(self.new)
        rows = [dict(asset='npcs/statuses.config', source=s, translation=t, id=str(i),
                     path='/statuses/generic/-', strategy='npc_status_lookup', generated_paths=[], method='manual')
                for i, (s,t) in enumerate(self.new.items())]
        self.data = dict(version=1, asset='scripts/actions/npc.lua', before_sha256=sha(self.before), after_sha256=sha(self.after),
                         upstream_sha256=sha(self.native), upstream_lf_sha256=sha(self.native.decode().replace('\r\n','\n').encode()),
                         generator_before_lf_sha256=sha(self.old_gen.encode()), generator_after_lf_sha256=sha(self.new_gen.encode()),
                         reviews=[dict(source=r['source'], before=self.old[r['source']], after=r['translation'], catalog_id=r['id'], path=r['path'])for r in rows[:2]])
        self.write('source/append_translated_catalog.jsonl', '\n'.join(json.dumps(r,ensure_ascii=False)for r in rows))
        self.write('source/manual_append.json', self.new_manual)
        self.write('tools/curated_append.py', self.new_gen)
        self.write_manifest()

    def write(self, name, text):
        (self.project/name).write_text(text, encoding='utf-8')

    def write_manifest(self):
        self.write('source/npc_status_semantic_review.json', json.dumps(self.data, ensure_ascii=False))

    def test_accepts_only_reviewed_values_and_regenerates_native_with_crlf(self):
        data = load_reviews(self.project)
        self.assertEqual(verify_reviewed_code(data,self.before,self.after),2)
        self.assertTrue(verify_native_regeneration(data,self.native,self.after))
        self.assertTrue(verify_canonical_delta(data,self.old_manual,self.new_manual,self.old_gen,self.new_gen))
        self.assertIn(b' or storage.statusText',self.after)

    def test_rejects_added_lookup_key_even_with_recomputed_file_hash(self):
        data=load_reviews(self.project);bad=self.after.replace(b'local fuJapaneseNpcStatuses = {',b'local fuJapaneseNpcStatuses = {\n  ["Extra"] = "Extra",')
        data['after_sha256']=sha(bad)
        with self.assertRaisesRegex(ValueError,'nonlookup code'):verify_reviewed_code(data,self.before,bad)

    def test_rejects_unreviewed_sibling_value_even_with_recomputed_file_hash(self):
        data=load_reviews(self.project);bad=self.after.replace('維持'.encode(),'変更'.encode());data['after_sha256']=sha(bad)
        with self.assertRaisesRegex(ValueError,'nonlookup code'):verify_reviewed_code(data,self.before,bad)

    def test_rejects_npc_behavior_change_even_with_recomputed_file_hash(self):
        data=load_reviews(self.project);bad=self.after.replace(b'npc.setStatusText(storage.statusText)',b'npc.setStatusText(nil)');data['after_sha256']=sha(bad)
        with self.assertRaisesRegex(ValueError,'nonlookup code'):verify_reviewed_code(data,self.before,bad)

    def test_rejects_removed_unknown_value_fallback(self):
        data=load_reviews(self.project);bad=self.after.replace(b' or storage.statusText',b'');data['after_sha256']=sha(bad)
        with self.assertRaisesRegex(ValueError,'nonlookup code'):verify_reviewed_code(data,self.before,bad)

    def test_rejects_rewriting_source_body_before_and_after(self):
        data=load_reviews(self.project);old=self.before+b'-- drift\n';new=self.after+b'-- drift\n';data.update(before_sha256=sha(old),after_sha256=sha(new))
        with self.assertRaisesRegex(ValueError,'native source'):verify_reviewed_code(data,old,new)

    def test_rejects_changed_native_script(self):
        with self.assertRaisesRegex(ValueError,'native source'):verify_native_regeneration(load_reviews(self.project),self.native+b'-- drift',self.after)

    def test_rejects_missing_review_for_a_changed_value(self):
        self.data['reviews']=self.data['reviews'][:1];self.write_manifest()
        with self.assertRaisesRegex(ValueError,'before table'):verify_reviewed_code(load_reviews(self.project),self.before,self.after)

    def test_rejects_catalog_control_identity_change(self):
        self.data['reviews'][0]['catalog_id']='other';self.write_manifest()
        with self.assertRaisesRegex(ValueError,'identity'):load_reviews(self.project)

    def test_rejects_wrong_render_strategy(self):
        p=self.project/'source/append_translated_catalog.jsonl';text=p.read_text(encoding='utf-8').replace('npc_status_lookup','indexed_guards');p.write_text(text,encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'identity'):load_reviews(self.project)

    def test_rejects_duplicate_review(self):
        self.data['reviews'].append(copy.deepcopy(self.data['reviews'][0]));self.write_manifest()
        with self.assertRaisesRegex(ValueError,'duplicate'):load_reviews(self.project)

    def test_rejects_manual_and_generator_mismatch(self):
        self.write('source/manual_append.json',self.old_manual)
        with self.assertRaisesRegex(ValueError,'generator'):load_reviews(self.project)

    def test_rejects_extra_curated_generator_code(self):
        data=load_reviews(self.project);bad=self.new_gen+'print("unrelated")\n';data['generator_after_lf_sha256']=sha(bad.encode())
        with self.assertRaisesRegex(ValueError,'generator code'):verify_canonical_delta(data,self.old_manual,self.new_manual,self.old_gen,bad)

    def test_rejects_unreviewed_manual_dictionary_value(self):
        data=load_reviews(self.project);bad=json.loads(self.new_manual);bad['Other']='変更'
        with self.assertRaisesRegex(ValueError,'dictionary changes'):verify_canonical_delta(data,self.old_manual,json.dumps(bad),self.old_gen,self.new_gen)

    def test_rejects_duplicate_curated_source(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):curated_mapping("STATUS = '''A\ta\nA\tb'''\nOTHER = {}\n")

    def test_no_manifest_retains_existing_projects_and_overlays_are_read_only(self):
        path=self.project/'source/npc_status_semantic_review.json';raw=path.read_text(encoding='utf-8');path.unlink()
        self.assertEqual(load_reviews(self.project)['reviews'],[])
        data=load_reviews(self.project,{path:raw});self.assertEqual(len(data['reviews']),2);self.assertFalse(path.exists())


if __name__=='__main__':
    unittest.main()

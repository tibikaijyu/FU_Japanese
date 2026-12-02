"""Apply explicitly reviewed source/before/after triples to catalogs and guarded patches.

The manual dictionary is the build input, so rebuilding cannot revive the old MT.
Preflight checks every input and patch before writing anything. Historical release
reports and baseline hashes are deliberately untouched.
"""
from __future__ import annotations

import argparse
from collections import defaultdict, Counter
import hashlib
import json
from pathlib import Path

from build import check_translation

PROJECT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def encode(data):
    return json.dumps(data, ensure_ascii=False, indent=2) + '\n'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace_guarded(document, pointer, english, before, after):
    count = 0
    if not isinstance(document, list):
        return count
    if all(isinstance(op, dict) and 'op' in op for op in document):
        guards = [op for op in document if op['op'] == 'test' and op['path'] == pointer and op.get('value') == english]
        matches = [op for op in document if op['op'] == 'replace' and op['path'] == pointer and op.get('value') in (before, after)]
        if len(guards) == 1 and len(matches) == 1:
            matches[0]['value'] = after
            return 1
    for child in document:
        if isinstance(child, list):
            count += replace_guarded(child, pointer, english, before, after)
    return count


def plan(project, mod, decisions):
    from context_semantic_overrides import context_review_mapping
    from semantic_overrides import normal
    _, contextual_rows = context_review_mapping(project)
    by_source = {}
    for entry in decisions:
        english = entry['source']
        if english in by_source:
            raise ValueError('Duplicate reviewed source: ' + english)
        if any(normal(row['source']) == normal(english) and row['translation'] != entry['after']
               for row in contextual_rows.values()):
            raise ValueError('Global review conflicts with a context-specific translation: ' + english)
        errors = check_translation(english, entry['after'])
        if errors:
            raise ValueError('Invalid reviewed translation: ' + repr((english, errors)))
        before_values = entry['before'] if isinstance(entry['before'], list) else [entry['before']]
        if not before_values or not all(isinstance(value, str) for value in before_values):
            raise ValueError('Expected exact reviewed old translation strings: ' + english)
        by_source[english] = {**entry, '_reviewed_before': before_values}
    outputs = {}
    documents = {}
    references = []
    found = Counter()
    for name in ('translated_catalog.jsonl', 'append_translated_catalog.jsonl'):
        path = project / 'source' / name
        rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        changed = False
        for row in rows:
            english = row['source']
            if english not in by_source:
                continue
            entry = by_source[english]
            previous = row['translation']
            if previous not in entry['_reviewed_before'] + [entry['after']]:
                raise ValueError('Catalog changed since review: ' + row['id'])
            found[english] += 1
            patch_path = mod / (row['asset'] + '.patch')
            if patch_path not in documents:
                documents[patch_path] = load(patch_path)
            pointers = row.get('generated_paths') or [row['path']]
            for pointer in pointers:
                count = replace_guarded(documents[patch_path], pointer, english, previous, entry['after'])
                if count != 1:
                    raise ValueError(f'Expected one exact guarded replacement, got {count}: {patch_path} {pointer}')
            references.append(dict(catalog=name, id=row['id'], asset=row['asset'], pointers=pointers,
                                   source=english, before=previous, after=entry['after'],
                                   review_scope=entry['review_scope'], rationale=entry['rationale']))
            row['translation'], row['method'] = entry['after'], 'manual'
            changed = True
        if changed:
            outputs[path] = ''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows)
    if set(by_source) != set(found):
        raise ValueError('Reviewed source absent from selected catalogs: ' + repr(set(by_source) - set(found)))
    for path, document in documents.items():
        outputs[path] = encode(document)
    manual_path = project / 'source/manual_semantic_review.json'
    manual = load(manual_path) if manual_path.exists() else {}
    for english, entry in by_source.items():
        manual[english] = entry['after']
    outputs[manual_path] = encode(dict(sorted(manual.items())))
    return outputs, references


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=PROJECT)
    parser.add_argument('--mod', type=Path, required=True)
    parser.add_argument('--review', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if args.report.exists():
        raise SystemExit('Use a new report path.')
    outputs, references = plan(args.project, args.mod, load(args.review))
    from semantic_overrides import plan as plan_variants
    variant_outputs, variants = plan_variants(args.project, args.mod, overlays=outputs)
    outputs.update(variant_outputs)
    manifest = []
    for path, text in outputs.items():
        before = path.read_bytes() if path.exists() else b''
        after = text.encode('utf-8')
        if before != after:
            manifest.append(dict(path=str(path), before_sha256=sha(before), after_sha256=sha(after)))
    if args.apply:
        for path, text in outputs.items():
            if path.exists() and path.read_bytes() == text.encode('utf-8'):
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(path.suffix + '.semantic.tmp')
            temporary.write_text(text, encoding='utf-8', newline='\n')
            temporary.replace(path)
    report = dict(applied=args.apply, reviewed_sources=len(load(args.review)), affected_fields=len(references),
                  affected_assets=len({r['asset'] for r in references}), changed_files=len(manifest),
                  files=manifest, references=references, variants=variants,
                  scope='Only listed lines/passages are reviewed. Historical release evidence is not refreshed.')
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(encode(report), encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key not in ('files', 'references')}, ensure_ascii=False))


if __name__ == '__main__':
    main()

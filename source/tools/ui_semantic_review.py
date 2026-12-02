"""Apply explicit UI-caption reviews while preserving complete guarded groups."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess

from build import check_translation
from ui_image_labels import button_group, overlay_group


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def reviews(project):
    path = Path(project) / 'source/ui_semantic_review.json'
    return load(path) if path.exists() else []


def reviewed_document(baseline, entries):
    """Return the exact approved source manifest and old/new guarded UI groups."""
    target = copy.deepcopy(baseline)
    by_id = {}
    for entry in target['entries']:
        if entry['id'] in by_id:
            raise ValueError('Duplicate UI entry identity')
        by_id[entry['id']] = entry
    old_by_id = {entry['id']: entry for entry in baseline['entries']}
    seen = set()
    counts = {}
    for review in entries:
        if set(review) - {'entry_id', 'label_name', 'asset', 'source', 'before', 'after',
                          'review_scope', 'rationale'}:
            raise ValueError('UI text review cannot change presentation or controls')
        key = review['entry_id'], review['label_name']
        if key in seen:
            raise ValueError('Duplicate UI review identity')
        seen.add(key)
        entry = by_id.get(review['entry_id'])
        if entry is None or entry['asset'] != review['asset']:
            raise ValueError('UI review entry/asset changed')
        asset = Path(entry['asset'])
        if asset.is_absolute() or asset.drive or '..' in asset.parts or '\\' in entry['asset']:
            raise ValueError('Unsafe UI asset path')
        if entry['kind'] == 'button':
            if review['label_name'] is not None:
                raise ValueError('Button caption review must use a null label_name')
            spec = entry
            source_matches = entry.get('source_image_text') == [review['source']]
        elif entry['kind'] == 'overlays':
            matches = [spec for spec in entry['labels'] if spec['name'] == review['label_name']]
            if len(matches) != 1:
                raise ValueError('Missing or ambiguous UI label')
            spec = matches[0]
            source_matches = spec['source'] == review['source']
        else:
            raise ValueError('Unsupported UI text review kind')
        if not source_matches or spec['text'] != review['before']:
            raise ValueError('Reviewed English or baseline UI text changed')
        if review['before'] == review['after'] or check_translation(review['source'], review['after']):
            raise ValueError('Invalid or empty UI text correction')
        spec['text'] = review['after']
        counts[entry['id']] = counts.get(entry['id'], 0) + 1
    compiler = {'button': button_group, 'overlays': overlay_group}
    groups = [dict(id=key, asset=by_id[key]['asset'],
                   before=compiler[by_id[key]['kind']](old_by_id[key]),
                   after=compiler[by_id[key]['kind']](by_id[key]),
                   fields=count)
              for key, count in counts.items()]
    return target, groups


def patch_groups(document):
    if isinstance(document, list):
        if document and all(isinstance(op, dict) and 'op' in op for op in document):
            yield document
        else:
            for child in document:
                yield from patch_groups(child)


def plan(project, mod, baseline=None):
    project, mod = Path(project), Path(mod)
    if baseline is None:
        repo = project.parent.resolve()
        baseline = json.loads(subprocess.check_output([
            'git', '-c', 'safe.directory=' + repo.as_posix(), '-C', str(repo),
            'show', 'HEAD:source/source/ui_image_labels.json']))
    approved, groups = reviewed_document(baseline, reviews(project))
    source_path = project / 'source/ui_image_labels.json'
    current = load(source_path)
    if current not in (baseline, approved):
        # A later review may start with earlier captions already applied.
        # Normalize only approved before/after text states; every other byte
        # of parsed manifest structure must still match the approved result.
        normalized = copy.deepcopy(current)
        try:
            for review in reviews(project):
                entry, = [e for e in normalized['entries'] if e['id'] == review['entry_id']]
                if entry['kind'] == 'button':
                    spec = entry
                else:
                    spec, = [s for s in entry['labels'] if s['name'] == review['label_name']]
                if spec['text'] not in (review['before'], review['after']):
                    raise ValueError('Unreviewed UI text')
                spec['text'] = review['after']
        except (KeyError, TypeError, ValueError):
            raise ValueError('UI manifest contains unreviewed changes') from None
        if normalized != approved:
            raise ValueError('UI manifest contains unreviewed changes')
    outputs = {}
    documents = {}
    for entry in groups:
        path = mod / (entry['asset'] + '.patch')
        if path not in documents:
            documents[path] = load(path)
        matches = [group for group in patch_groups(documents[path])
                   if group == entry['before'] or group == entry['after']]
        if len(matches) != 1:
            raise ValueError('Missing, changed or ambiguous guarded UI group: ' + entry['id'])
        matches[0][:] = copy.deepcopy(entry['after'])
    for path, document in documents.items():
        if document != load(path):
            outputs[path] = json.dumps(document, ensure_ascii=False, indent=2) + '\n'
    if current != approved:
        outputs[source_path] = json.dumps(approved, ensure_ascii=False, indent=2) + '\n'
    return outputs, dict(reviewed_fields=sum(entry['fields'] for entry in groups),
                         guarded_groups=len(groups), changed_files=len(outputs),
                         bitmap_files_modified=0, game_launched=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--mod', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if args.report.exists():
        raise SystemExit('Use a fresh report path.')
    outputs, report = plan(args.project, args.mod)
    changes = []
    for path, text in outputs.items():
        changes.append(dict(path=str(path), before_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                            after_sha256=hashlib.sha256(text.encode('utf-8')).hexdigest()))
    # All source, identity, group and presentation checks complete before writing.
    if args.apply:
        for path, text in outputs.items():
            path.write_text(text, encoding='utf-8', newline='\n')
    result = dict(**report, applied=args.apply, files=changes,
                  scope='Only explicitly reviewed overlay/button caption text. Geometry, font, controls and source-image guards retained; historical build reports are not refreshed.')
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()

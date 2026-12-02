"""Compile fully reviewed translations for exact, differing native source text.

These branches own a translation that differs from the catalog's translation.
LF/CRLF-only aliases remain in native_source_variants, with one shared target.
"""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re


def review_source(entry):
    return entry['native_source'].replace('\r\n', '\n')


def load_branches(project, catalog_rows=None):
    from build import check_translation
    project = Path(project)
    path = project / 'source/native_translation_branches.json'
    if not path.exists():
        return []
    document = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(document, dict) or document.get('version') != 1 or not isinstance(document.get('entries'), list):
        raise ValueError('Invalid native translation branch manifest')
    if catalog_rows is None:
        catalog_rows = [json.loads(line)
                        for name in ('translated_catalog.jsonl', 'append_translated_catalog.jsonl')
                        for line in (project / 'source' / name).read_text(encoding='utf-8').splitlines()]
    rows = {}
    for row in catalog_rows:
        rows.setdefault(row['id'], []).append(row)
    seen_ids, seen_guards = set(), set()
    for entry in document['entries']:
        if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) for k in
                ('id', 'catalog_id', 'asset', 'path', 'canonical_source', 'native_source', 'translation')):
            raise ValueError('Native translation branches require exact string identities')
        if not entry['id'] or entry['id'] in seen_ids:
            raise ValueError('Duplicate or empty native translation branch id')
        seen_ids.add(entry['id'])
        candidates = rows.get(entry['catalog_id'], [])
        if len(candidates) != 1 or any(candidates[0][k] != entry[v] for k, v in
                [('asset', 'asset'), ('path', 'path'), ('source', 'canonical_source')]):
            raise ValueError('Native translation branch catalog identity changed')
        asset = PurePosixPath(entry['asset'])
        if (not entry['asset'] or asset.is_absolute() or '..' in asset.parts
                or '\\' in entry['asset'] or ':' in entry['asset'] or not entry['path'].startswith('/')
                or re.search(r'~(?![01])', entry['path'])):
            raise ValueError('Unsafe native translation branch path')
        if (not entry['native_source'].strip() or '\r' in review_source(entry)
                or review_source(entry) == entry['canonical_source'].replace('\r\n', '\n')):
            raise ValueError('LF/CRLF-only sources must use native_source_variants')
        if entry.get('review_scope') != 'whole_passage':
            raise ValueError('Native translation branches require a full source review')
        if not re.fullmatch('[0-9a-f]{64}', entry.get('native_asset_sha256', '')):
            raise ValueError('Native translation branch needs a pinned asset hash')
        patch_hash = entry.get('native_patch_sha256')
        if patch_hash is not None and not re.fullmatch('[0-9a-f]{64}', patch_hash):
            raise ValueError('Invalid native translation branch patch hash')
        if check_translation(entry['native_source'], entry['translation']):
            raise ValueError('Invalid native translation branch translation')
        key = (entry['asset'], entry['path'], review_source(entry))
        if key in seen_guards:
            raise ValueError('Duplicate native translation branch source')
        seen_guards.add(key)
    return document['entries']


def guarded_group(entry):
    return [
        {'op': 'test', 'path': entry['path'], 'value': entry['native_source']},
        {'op': 'replace', 'path': entry['path'], 'value': entry['translation']},
    ]


def _matches(document, entry, source):
    from semantic_overrides import groups
    return [group for group in groups(document) if any(
        op['op'] == 'test' and op.get('path') == entry['path'] and op.get('value') == source
        for op in group)]


def _native_group(document, entry):
    existing = _matches(document, entry, entry['native_source'])
    expected = guarded_group(entry)
    if (len(existing) != 1 or len(existing[0]) != 2 or existing[0][0] != expected[0]
            or {k: v for k, v in existing[0][1].items() if k != 'value'}
            != {k: v for k, v in expected[1].items() if k != 'value'}
            or not isinstance(existing[0][1].get('value'), str)):
        raise ValueError('Missing, ambiguous or modified native translation branch guard')
    return existing[0]


def apply_branches(document, entries):
    added, updated = 0, 0
    for entry in entries:
        originals = _matches(document, entry, entry['canonical_source'])
        if (len(originals) != 1
                or sum(op['op'] == 'replace' and op['path'] == entry['path'] for op in originals[0]) != 1
                or not any(op['op'] == 'test' and op.get('path') == entry['path']
                           and op.get('value') == entry['canonical_source'] and not op.get('inverse')
                           for op in originals[0])):
            raise ValueError('Native translation branch needs exactly one canonical guard')
        existing = _matches(document, entry, entry['native_source'])
        if existing:
            group = _native_group(document, entry)
            if group[1]['value'] != entry['translation']:
                group[1]['value'] = entry['translation']
                updated += 1
        else:
            if document and all(isinstance(op, dict) and 'op' in op for op in document):
                document = [document]
            document.append(guarded_group(entry))
            added += 1
    return document, added, updated


def generated_rows(project, mod):
    """Read the generated guard's actual value, exposing a stale target too."""
    for entry in load_branches(project):
        path = Path(mod) / (entry['asset'] + '.patch')
        document = json.loads(path.read_text(encoding='utf-8'))
        group = _native_group(document, entry)
        actual = group[1]['value']
        yield dict(branch_id=entry['id'], asset=entry['asset'], path=entry['path'],
                   source=review_source(entry), translation=actual,
                   canonical_translation=entry['translation'], generated_input_matches=actual == entry['translation'],
                   canonical_catalog_id=entry['catalog_id'],
                   native_source_sha256=hashlib.sha256(entry['native_source'].encode('utf-8')).hexdigest(),
                   native_asset_sha256=entry['native_asset_sha256'],
                   native_patch_sha256=entry.get('native_patch_sha256'))
